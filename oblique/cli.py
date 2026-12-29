"""Command line interface for the Oblique AV engine.

The CLI consolidates the old shell scripts into a structured ``argparse`` based
interface.  It provides a ``start`` command for launching patches or a REPL
workspace.  Every sub-command supports ``--dry-run`` for surfacing the resolved
configuration without launching the engine and exposes shared flags for
logging, window configuration and shader reloading.
"""

from __future__ import annotations

# Point pyglfw at the Homebrew shared GLFW so it doesn't load its own bundled
# copy.  This prevents ObjC class collisions with dearpygui (which also bundles
# GLFW) on macOS.
import os as _os
import subprocess as _sp

if "PYGLFW_LIBRARY" not in _os.environ:
    try:
        _prefix = _sp.check_output(["brew", "--prefix", "glfw"], stderr=_sp.DEVNULL, text=True).strip()
        _dylib = f"{_prefix}/lib/libglfw.3.dylib"
        if _os.path.isfile(_dylib):
            _os.environ["PYGLFW_LIBRARY"] = _dylib
    except Exception:
        pass

import argparse
import contextlib
import importlib
import importlib.util
import json
import os
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Callable, Optional, Sequence, Tuple

from oblique.core.errors import CliError, ExitCode
from oblique.core.logger import configure_logging, error, info
from oblique.core.oblique_engine import ObliqueEngine
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.paths import resolve_asset_path

REPL_SANDBOX_DIR_NAME = ".oblique"


@dataclass
class PatchReference:
    """Patch descriptor storing module or file source information."""

    module_name: str
    function_name: str
    kind: str  # either "module" or "file"
    source: str

    def load_module(self, reload: bool = False) -> ModuleType:
        """Return a module object for this patch reference."""

        if self.kind == "module":
            try:
                if reload and self.module_name in sys.modules:
                    module = importlib.reload(sys.modules[self.module_name])
                else:
                    module = importlib.import_module(self.module_name)
            except ModuleNotFoundError as exc:
                raise CliError(
                    cause=f"Patch module '{self.module_name}' could not be imported.",
                    hint="Ensure the module is on PYTHONPATH or provide a file path.",
                    exit_code=ExitCode.USAGE,
                ) from exc
            return module

        path = Path(self.source)
        if reload and self.module_name in sys.modules:
            del sys.modules[self.module_name]

        spec = importlib.util.spec_from_file_location(self.module_name, path)
        if spec is None or spec.loader is None:
            raise CliError(
                cause=f"Failed to load patch from '{path}'.",
                hint="Ensure the file exists and is a valid Python module.",
                exit_code=ExitCode.IO,
            )

        module = importlib.util.module_from_spec(spec)
        sys.modules[self.module_name] = module
        try:
            spec.loader.exec_module(module)
        except FileNotFoundError as exc:
            raise CliError(
                cause=f"Patch file '{path}' not found.",
                hint="Verify the path or run with an existing module.",
                exit_code=ExitCode.IO,
            ) from exc
        return module


@dataclass
class StartConfiguration:
    """Resolved configuration for ``oblique start``."""

    patch: PatchReference
    width: int
    height: int
    fps: int
    monitor: Optional[int]
    hot_reload_shaders: bool
    log_level: str
    log_file: Optional[str]


def print_cli_error(err: CliError) -> None:
    """Pretty-print a CLI error with hint information."""

    sys.stderr.write(f"error: {err.cause}\n")
    if err.hint:
        sys.stderr.write(f"hint: {err.hint}\n")


def sanitize_module_name(path: Path) -> str:
    """Create a deterministic module name for a patch file path."""

    sanitized = re.sub(r"\W+", "_", str(path.with_suffix("")))
    return f"oblique_patch_{abs(hash(sanitized))}"


def parse_patch_reference(raw: str) -> PatchReference:
    """Parse user supplied patch target into a :class:`PatchReference`."""

    target = raw
    if ":" in target:
        module_part, function = target.split(":", 1)
    else:
        module_part, function = target, "oblique_patch"

    candidate = Path(module_part)
    if candidate.exists() and candidate.suffix == ".py":
        module_name = sanitize_module_name(candidate.resolve())
        return PatchReference(
            module_name=module_name,
            function_name=function,
            kind="file",
            source=str(candidate.resolve()),
        )

    module_name = module_part.replace("/", ".")
    return PatchReference(
        module_name=module_name,
        function_name=function,
        kind="module",
        source=module_name,
    )


def instantiate_patch(
    patch_ref: PatchReference,
    width: int,
    height: int,
    reload: bool = False,
    pixel_ratio: int = 2,
) -> Tuple[ObliquePatch, ModuleType, Path]:
    """Instantiate a patch from a reference and return module + file path."""

    module = patch_ref.load_module(reload=reload)
    if not hasattr(module, patch_ref.function_name):
        raise CliError(
            cause=(f"Patch function '{patch_ref.function_name}' not found in module '{patch_ref.module_name}'."),
            hint="Use module:function syntax or update the patch file.",
            exit_code=ExitCode.USAGE,
        )

    factory: Callable[[int, int], ObliquePatch] = getattr(module, patch_ref.function_name)

    patch = factory(width * pixel_ratio, height * pixel_ratio)
    module_path = Path(module.__file__).resolve() if module.__file__ else Path()
    return patch, module, module_path


def resolve_start_configuration(args: argparse.Namespace) -> StartConfiguration:
    """Translate parsed arguments into a :class:`StartConfiguration`."""

    if args.target is None or args.target == "repl":
        raise CliError(
            cause="No patch was provided to 'oblique start'.",
            hint="Pass a module path like 'projects.demo.demo_audio_file' or a patch file path.",
            exit_code=ExitCode.USAGE,
        )

    if args.extra_target is not None:
        raise CliError(
            cause="Unexpected extra positional argument provided to 'oblique start'.",
            hint="Use 'oblique start repl [--patch …]' or 'oblique start <patch>'.",
            exit_code=ExitCode.USAGE,
        )

    if args.hot_reload_python:
        raise CliError(
            cause="Python hot reload is only available when launching the REPL.",
            hint="Run 'oblique start repl --hot-reload-python'.",
            exit_code=ExitCode.USAGE,
        )

    patch_ref = parse_patch_reference(args.target)
    return StartConfiguration(
        patch=patch_ref,
        width=args.width,
        height=args.height,
        fps=args.fps,
        monitor=args.monitor,
        hot_reload_shaders=args.hot_reload_shaders,
        log_level=args.log_level,
        log_file=args.log_file,
    )


def format_start_plan(config: StartConfiguration) -> str:
    """Return a human readable description of the start configuration."""

    plan = textwrap.dedent(
        f"""
        Patch: {config.patch.module_name}:{config.patch.function_name}
        Window: {config.width}x{config.height} @ {config.fps} fps
        Monitor: {config.monitor if config.monitor is not None else "default"}
        Logging: level={config.log_level}{" file=" + config.log_file if config.log_file else ""}
        Shader hot reload: {"enabled" if config.hot_reload_shaders else "disabled"}
        """
    ).strip()

    return plan


def run_start(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique start`` command."""
    from oblique.core.renderer import set_debug_mode

    set_debug_mode(args.debug)

    if args.target == "repl":
        sys.stderr.write("WARNING: 'oblique start repl' is deprecated. Use 'oblique live' instead.\n")
        live_args = argparse.Namespace(
            target=args.extra_target,
            width=args.width,
            height=args.height,
            fps=args.fps,
            log_level=args.log_level,
            log_file=args.log_file,
            dry_run=args.dry_run,
            hot_reload_shaders=args.hot_reload_shaders,
            hot_reload_python=args.hot_reload_python,
            monitor=args.monitor,
            debug=args.debug,
        )
        return run_live(live_args)

    try:
        config = resolve_start_configuration(args)
    except CliError as err:
        print_cli_error(err)
        return err.exit_code

    plan = format_start_plan(config)

    if args.dry_run:
        print(plan)
        return ExitCode.OK

    configure_logging(
        level=config.log_level,
        log_to_file=config.log_file is not None,
        log_file_path=config.log_file,
    )

    info(plan)

    try:
        patch, _, _ = instantiate_patch(
            config.patch,
            config.width,
            config.height,
        )
    except CliError as err:
        print_cli_error(err)
        return err.exit_code
    except Exception as exc:  # pragma: no cover - defensive logging
        error(f"Unexpected error while loading patch: {exc}")
        return ExitCode.INTERNAL

    engine = ObliqueEngine(
        patch=patch,
        width=config.width,
        height=config.height,
        target_fps=config.fps,
        hot_reload_shaders=config.hot_reload_shaders,
        monitor=config.monitor,
    )

    try:
        engine.run()
    except KeyboardInterrupt:
        info("Shutting down…")
        return ExitCode.OK
    except Exception as exc:  # pragma: no cover - depends on runtime env
        error(f"Engine error: {exc}")
        return ExitCode.INTERNAL

    return ExitCode.OK


def ensure_repl_template() -> Tuple[str, Path, bool]:
    """Ensure the REPL sandbox template exists and return its metadata."""

    override = os.environ.get("OBLIQUE_REPL_DIR")
    sandbox_dir = Path(override).expanduser() if override else Path.cwd() / REPL_SANDBOX_DIR_NAME
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    target = sandbox_dir / "repl_patch.py"

    created = False
    if target.exists():
        if target.is_dir():
            raise CliError(
                cause=f"REPL template path '{target}' is a directory.",
                hint="Remove the directory or set OBLIQUE_REPL_DIR to a writable location.",
                exit_code=ExitCode.IO,
            )
    else:
        try:
            target.write_text(_read_repl_template(), encoding="utf-8")
        except OSError as exc:
            raise CliError(
                cause=f"Unable to write REPL template to '{target}'.",
                hint="Check filesystem permissions or available disk space.",
                exit_code=ExitCode.IO,
            ) from exc
        created = True

    module_name = "repl_patch"

    sandbox_path = str(sandbox_dir.resolve())
    if sandbox_path not in sys.path:
        sys.path.insert(0, sandbox_path)

    return module_name, target, created


def run_live(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique live`` command."""
    from oblique.core.renderer import set_debug_mode

    set_debug_mode(getattr(args, "debug", False))

    patch_module: str
    patch_function: str
    created = False

    if args.target is not None:
        try:
            patch_ref = parse_patch_reference(args.target)
            patch_ref.load_module()
        except CliError as err:
            print_cli_error(err)
            return err.exit_code
        patch_module = patch_ref.module_name
        patch_function = patch_ref.function_name
    else:
        try:
            patch_module, created_file, created = ensure_repl_template()
            patch_function = "temp_patch"
        except CliError as err:
            print_cli_error(err)
            return err.exit_code

    plan_lines = [
        f"Patch module: {patch_module}:{patch_function}",
        f"Resolution: {args.width}x{args.height}",
        f"FPS: {args.fps}",
        f"Shader hot reload: {'enabled' if args.hot_reload_shaders else 'disabled'}",
        f"Python hot reload: {'enabled' if args.hot_reload_python else 'disabled'}",
        "TUI control surface: enabled",
    ]
    plan = "\n".join(plan_lines)

    if args.dry_run:
        print(plan)
        return ExitCode.OK

    live_args = [
        "live",
        patch_module,
        patch_function,
        "--width",
        str(args.width),
        "--height",
        str(args.height),
        "--fps",
        str(args.fps),
        "--log-level",
        args.log_level,
    ]
    if args.log_file:
        live_args.extend(["--log-file", args.log_file])
    if getattr(args, "monitor", None) is not None:
        live_args.extend(["--monitor", str(args.monitor)])
    if not args.hot_reload_shaders:
        live_args.append("--no-hot-reload-shaders")
    if not args.hot_reload_python:
        live_args.append("--no-hot-reload-python")

    original_argv = sys.argv
    try:
        sys.argv = live_args
        from oblique import live as live_module

        live_module.main()
    finally:
        sys.argv = original_argv

    return ExitCode.OK


def run_render(args: argparse.Namespace) -> ExitCode:  # noqa: C901
    """Implementation of the ``oblique render`` command."""
    from oblique.core.logger import configure_logging
    from oblique.core.renderer import set_debug_mode

    configure_logging(level=args.log_level)
    set_debug_mode(args.debug)

    from oblique.core.frame import frame_count, frame_times

    sequence = args.duration is not None or args.frames is not None
    problem = None
    if args.fps <= 0:
        problem = "--fps must be > 0"
    elif args.duration is not None and args.duration < 0:
        problem = "--duration must be >= 0"
    elif args.frames is not None and args.frames <= 0:
        problem = "--frames must be > 0"
    elif args.duration is not None and args.frames is not None:
        problem = "use either --duration or --frames, not both"
    elif not args.warmup >= 0:
        problem = "--warmup must be >= 0"
    elif args.start is not None and args.t is not None:
        problem = "use either --t (a single frame) or --start (a sequence), not both"
    elif args.start is not None and not sequence:
        problem = "--start needs --duration or --frames; use --t for a single frame"
    if problem:
        sys.stderr.write(f"error: {problem}\n")
        return ExitCode.USAGE

    t = args.t if args.t is not None else 0.0
    start = args.start if args.start is not None else t
    count = frame_count(args.duration, args.fps) if args.duration is not None else args.frames or 1
    times = frame_times(start, count, args.fps)
    end_t = start + count / args.fps

    try:
        patch_ref = parse_patch_reference(args.target)
    except CliError as err:
        print_cli_error(err)
        return err.exit_code

    from oblique.inputs.audio.sources import AudioDeviceError

    def build(width: int, height: int) -> ObliquePatch:
        try:
            return instantiate_patch(patch_ref, width, height, pixel_ratio=1)[0]
        except (CliError, AudioDeviceError):
            raise  # the renderer and the handler below know these
        except Exception as exc:
            raise CliError(
                f"Unexpected error while loading patch: {exc}", "Check the patch.", ExitCode.INTERNAL
            ) from exc

    from oblique.core.headless_renderer import HeadlessRenderer

    try:
        with HeadlessRenderer(build, args.width, args.height, audio=args.audio, warmup=args.warmup) as renderer:
            output: Optional[str] = args.output
            output_dir: Optional[str] = args.output_dir

            # --inspect without output: print frame stats and exit
            if args.inspect and output is None and output_dir is None:
                stats = renderer.inspect_sequence(times, args.fps) if sequence else renderer.inspect(t)
                print(json.dumps(stats, indent=2))
                return ExitCode.OK

            if output is None and output_dir is None:
                sys.stderr.write(
                    "error: provide --output PATH or --output-dir DIR\n"
                    "hint: use --inspect to print frame stats without saving\n"
                )
                return ExitCode.USAGE

            # Single frame
            if output is not None and not sequence:
                renderer.render_to_file(t, output)
                if args.inspect:
                    print(json.dumps(renderer.inspect(t), indent=2))
                return ExitCode.OK

            # Video output
            if output is not None:
                ext = Path(output).suffix.lower()
                if ext in (".mp4", ".mov", ".gif"):
                    renderer.render_video(start, end_t, args.fps, output, sound=not args.no_audio)
                    if args.inspect:
                        print(json.dumps(renderer.inspect_sequence(times, args.fps), indent=2))
                    return ExitCode.OK
                # Fallback: treat as single frame
                renderer.render_to_file(start, output)
                if args.inspect:
                    print(json.dumps(renderer.inspect(start), indent=2))
                return ExitCode.OK

            # Sequence to directory
            if output_dir is not None:
                renderer.render_sequence(times, output_dir, args.fps)
                if args.inspect:
                    print(json.dumps(renderer.inspect_sequence(times, args.fps), indent=2))
                return ExitCode.OK

    except CliError as err:
        print_cli_error(err)
        return err.exit_code
    except RuntimeError as exc:
        error(f"Render error: {exc}")
        return ExitCode.GPU

    return ExitCode.OK


def run_bench(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique bench`` command."""
    # Standard output carries only the result, so logs and patch chatter go to standard error.
    with contextlib.redirect_stdout(sys.stderr):
        configure_logging(level=args.log_level, log_to_file=False)
        try:
            from oblique.core import bench

            if (args.target is None) != args.suite:
                raise CliError(
                    cause="Give 'oblique bench' either a patch or --suite.",
                    hint="Run 'oblique bench <patch>' or 'oblique bench --suite'.",
                    exit_code=ExitCode.USAGE,
                )
            width, height = bench.parse_size(args.size)
            old = bench.load_result(args.compare) if args.compare else None
            options = {
                "width": width,
                "height": height,
                "frames": args.frames,
                "warmup": args.warmup,
                "audio": args.audio,
            }
            if args.suite:
                result = bench.run_suite(**options)
            else:
                patch_ref = parse_patch_reference(args.target)
                result = bench.run_bench(
                    lambda w, h: instantiate_patch(patch_ref, w, h, pixel_ratio=1)[0],
                    name=args.target,
                    **options,
                )
            output = args.output or (bench.SUITE_OUTPUT if args.suite else None)
            if output:
                bench.save_result(result, output)
        except CliError as err:
            print_cli_error(err)
            return err.exit_code
        except Exception as exc:
            error(f"Benchmark failed: {exc}")
            return ExitCode.INTERNAL

    print(json.dumps(result, indent=2) if args.json else bench.format_result(result))
    if old is not None:
        print(bench.compare(old, result), file=sys.stderr if args.json else sys.stdout)
    if output:
        print(f"Wrote {output}", file=sys.stderr)
    return ExitCode.OK


def run_list_monitors(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique list-monitors`` command."""
    import glfw

    if not glfw.init():
        sys.stderr.write("error: failed to initialize GLFW\n")
        return ExitCode.GPU

    try:
        monitors = glfw.get_monitors()
        if not monitors:
            print("No monitors found.")
            return ExitCode.OK

        primary = glfw.get_primary_monitor()
        id_w = max(2, len(str(len(monitors) - 1)))
        print(f"{'ID':<{id_w}}  {'Name':<30}  {'Resolution':>15}  {'Hz':>4}  Primary")
        print(f"{'-' * id_w}  {'-' * 30}  {'-' * 15}  {'-' * 4}  {'-' * 7}")
        for i, mon in enumerate(monitors):
            raw_name = glfw.get_monitor_name(mon) or "Unknown"
            name = raw_name.decode() if isinstance(raw_name, bytes) else raw_name
            vm = glfw.get_video_mode(mon)
            res = f"{vm.size[0]}x{vm.size[1]}" if vm else "?"
            hz = str(vm.refresh_rate) if vm else "?"
            is_primary = "yes" if mon == primary else ""
            print(f"{i:<{id_w}}  {name:<30}  {res:>15}  {hz:>4}  {is_primary}")
    finally:
        glfw.terminate()

    return ExitCode.OK


def run_list_devices(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique list-devices`` command."""
    import sounddevice as sd

    try:
        all_devices = sd.query_devices()
    except Exception as exc:
        sys.stderr.write(f"error: unable to enumerate audio devices: {exc}\n")
        return ExitCode.DEVICE

    audio_rows = []
    for idx, dev in enumerate(all_devices):
        inp = int(dev.get("max_input_channels", 0))
        out = int(dev.get("max_output_channels", 0))
        if inp == 0 and out == 0:
            continue
        audio_rows.append((idx, dev.get("name", "?"), inp, out))

    if audio_rows:
        id_w = max(len("ID"), *(len(str(r[0])) for r in audio_rows))
        name_w = max(len("Name"), *(len(r[1]) for r in audio_rows))
        hdr = f"{'ID':<{id_w}}  {'Name':<{name_w}}  {'In':>3}  {'Out':>3}"
        print("Audio devices")
        print(hdr)
        print("-" * len(hdr))
        for dev_id, name, inp, out in audio_rows:
            print(f"{dev_id:<{id_w}}  {name:<{name_w}}  {inp:>3}  {out:>3}")
    else:
        print("No audio devices found.")

    print()

    try:
        import mido

        midi_inputs = mido.get_input_names()
        midi_outputs = mido.get_output_names()
    except Exception:
        midi_inputs = []
        midi_outputs = []

    all_midi = sorted(set(midi_inputs) | set(midi_outputs))
    if all_midi:
        name_w = max(len("Name"), *(len(n) for n in all_midi))
        hdr = f"{'Name':<{name_w}}  {'In':>3}  {'Out':>3}"
        print("MIDI devices")
        print(hdr)
        print("-" * len(hdr))
        for name in all_midi:
            is_in = "yes" if name in midi_inputs else " - "
            is_out = "yes" if name in midi_outputs else " - "
            print(f"{name:<{name_w}}  {is_in:>3}  {is_out:>3}")
    else:
        print("No MIDI devices found.")

    return ExitCode.OK


def run_list_modules(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique list-modules`` command."""
    try:
        from oblique.core.registry import discover_modules, module_spec_to_dict, search_modules

        discover_modules()
        specs = search_modules(query=None, tags=args.tag, category=args.category)
    except Exception as exc:
        error(f"Unable to discover modules: {exc}")
        return ExitCode.INTERNAL

    if args.json:
        payload = [module_spec_to_dict(spec) for spec in specs]
        print(json.dumps(payload, indent=2))
        return ExitCode.OK

    if not specs:
        print("No modules found.")
        return ExitCode.OK

    name_width = max(len("Name"), *(len(spec.name) for spec in specs))
    category_width = max(len("Category"), *(len(spec.category) for spec in specs))
    print(f"{'Name':<{name_width}}  {'Category':<{category_width}}  Description")
    print(f"{'-' * name_width}  {'-' * category_width}  {'-' * len('Description')}")
    for spec in specs:
        print(f"{spec.name:<{name_width}}  {spec.category:<{category_width}}  {spec.description}")
    return ExitCode.OK


def run_describe(args: argparse.Namespace) -> ExitCode:
    """Implementation of the ``oblique describe`` command."""
    try:
        from oblique.core.registry import discover_modules, get_registry, module_spec_to_dict

        discover_modules()
        registry = get_registry()
    except Exception as exc:
        error(f"Unable to discover modules: {exc}")
        return ExitCode.INTERNAL

    spec = registry.get(args.module_name)
    if spec is None:
        spec = next(
            (item for item in registry.values() if item.name.lower() == args.module_name.lower()),
            None,
        )

    if spec is None:
        sys.stderr.write(
            f"error: unknown module '{args.module_name}'\n"
            "hint: run 'oblique list-modules' to view available module names\n"
        )
        return ExitCode.USAGE

    if args.json:
        print(json.dumps(module_spec_to_dict(spec), indent=2))
        return ExitCode.OK

    print(f"Name: {spec.name}")
    print(f"Category: {spec.category}")
    print(f"Class: {spec.module_class}")
    print(f"Shader: {spec.shader_path}")
    print(f"Cost: {spec.cost_hint}")
    print(f"Tags: {', '.join(spec.tags)}")
    print("Inputs: " + (", ".join(spec.inputs) if spec.inputs else "(none)"))
    print("Outputs: " + (", ".join(spec.outputs) if spec.outputs else "(none)"))
    print(f"Description: {spec.description}")
    print("Parameters:")
    if not spec.params:
        print("  (none)")
    else:
        for param in spec.params:
            pieces = [param.type]
            if param.min is not None or param.max is not None:
                pieces.append(f"range={param.min}..{param.max}")
            if param.default is not None:
                pieces.append(f"default={param.default}")
            if param.description:
                pieces.append(param.description)
            detail = " | ".join(pieces)
            print(f"  - {param.name}: {detail}")
    return ExitCode.OK


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level argument parser."""

    parser = argparse.ArgumentParser(prog="oblique", description="Oblique CLI")

    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True

    start_parser = subparsers.add_parser("start", help="Launch a patch or REPL")
    start_parser.add_argument(
        "target",
        nargs="?",
        help="Patch module path, patch file, or 'repl' to open the interactive workspace",
    )
    start_parser.add_argument(
        "extra_target",
        nargs="?",
        help="Optional patch reference when launching the REPL",
    )
    start_parser.add_argument("--width", type=int, default=800)
    start_parser.add_argument("--height", type=int, default=600)
    start_parser.add_argument("--fps", type=int, default=60)
    start_parser.add_argument("--monitor", type=int, default=None)
    start_parser.add_argument(
        "--hot-reload-shaders",
        action="store_true",
        help="Reload GLSL shaders when files change",
    )
    start_parser.add_argument(
        "--hot-reload-python",
        action="store_true",
        help="Reload the patch module automatically (REPL only)",
    )
    start_parser.add_argument("--log-level", default="INFO")
    start_parser.add_argument("--log-file")
    start_parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable shader/uniform contract mismatch warnings",
    )
    start_parser.add_argument("--dry-run", action="store_true")
    start_parser.set_defaults(func=run_start)

    render_parser = subparsers.add_parser(
        "render",
        help="Render a patch headlessly to image(s) or video",
        description="Render a patch off screen. The audio moves with the picture: each frame hears the "
        "audio up to its own time.",
    )
    render_parser.add_argument("target", help="Patch module path or file (same syntax as 'start')")
    render_parser.add_argument("--t", type=float, default=None, help="Time in seconds of a single frame (default: 0.0)")
    render_parser.add_argument(
        "--start",
        type=float,
        default=None,
        metavar="SECS",
        help="Time of the first frame of a sequence or video (needs --duration or --frames; default: --t)",
    )
    render_parser.add_argument(
        "--output",
        default=None,
        metavar="PATH",
        help="Output path: .png for a single frame, .mp4/.mov (with sound) or .gif for video",
    )
    render_parser.add_argument(
        "--output-dir", default=None, metavar="DIR", help="Directory for a PNG sequence (frame_0000.png, …)"
    )
    render_parser.add_argument(
        "--duration", type=float, default=None, metavar="SECS", help="Duration in seconds for sequences and video"
    )
    render_parser.add_argument(
        "--frames",
        type=int,
        default=None,
        metavar="N",
        help="Number of frames to render (used when --duration is not set)",
    )
    render_parser.add_argument("--fps", type=int, default=30, help="Frames per second (default: 30)")
    render_parser.add_argument("--width", type=int, default=800)
    render_parser.add_argument("--height", type=int, default=600)
    render_parser.add_argument(
        "--audio",
        default="patch",
        metavar="SOURCE",
        help="Audio source that replaces the patch's file and device inputs: "
        "test:<groove|click120|silence|sweep>, a WAV/FLAC/AIFF/OGG path, or 'patch' (default). "
        "Live devices (device:<name>) are not allowed here",
    )
    render_parser.add_argument(
        "--warmup",
        type=float,
        default=2.0,
        metavar="SECS",
        help="Seconds rendered at 30 fps before a single frame, so trails and analysis are settled "
        "(default: 2.0; 0 turns it off). Sequences and video have no run-up",
    )
    render_parser.add_argument(
        "--no-audio",
        action="store_true",
        help="Video without a soundtrack. By default an .mp4/.mov carries the patch's audio "
        "(from --start for the length of the video); GIF is always silent",
    )
    render_parser.add_argument(
        "--inspect",
        action="store_true",
        help="Print JSON frame stats (and temporal stats for multi-frame timelines), "
        "with audio_rms and audio_peak for the 50 ms before t",
    )
    render_parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable shader/uniform contract mismatch warnings",
    )
    render_parser.add_argument("--log-level", default="WARNING")
    render_parser.set_defaults(func=run_render)

    bench_parser = subparsers.add_parser(
        "bench",
        help="Measure the frame time and GL allocations of a patch",
        description=(
            "Render a patch off screen as fast as possible and report frame time, CPU time, "
            "GL objects created per frame and texture memory. "
            "Frames step 1/60 s from 10 s, and the audio is stepped with them."
        ),
    )
    bench_parser.add_argument("target", nargs="?", help="Patch module path or file (same syntax as 'start')")
    bench_parser.add_argument("--frames", type=int, default=300, help="Frames to measure (default: 300)")
    bench_parser.add_argument("--warmup", type=int, default=30, help="Frames rendered first, unmeasured (default: 30)")
    bench_parser.add_argument("--size", default="1920x1080", metavar="WxH", help="Frame size (default: 1920x1080)")
    bench_parser.add_argument(
        "--audio",
        default="test:groove",
        metavar="SOURCE",
        help="Audio source that replaces the patch's file and device inputs: "
        "test:<groove|click120|silence|sweep>, a WAV/FLAC/AIFF/OGG path, or 'patch' to leave the patch's "
        "own (default: test:groove). Live devices (device:<name>) are not allowed here",
    )
    bench_parser.add_argument("--json", action="store_true", help="Print one JSON object")
    bench_parser.add_argument(
        "--suite",
        action="store_true",
        help="Run the six reference patches and projects.umbra.patch (needs a source checkout)",
    )
    bench_parser.add_argument(
        "--output", default=None, metavar="PATH", help="Write the JSON result to PATH (--suite default: bench.json)"
    )
    bench_parser.add_argument(
        "--compare",
        default=None,
        metavar="OLD.json",
        help="Print the change per number since an earlier result (on standard error with --json)",
    )
    bench_parser.add_argument("--log-level", default="WARNING")
    bench_parser.set_defaults(func=run_bench)

    list_monitors_parser = subparsers.add_parser(
        "list-monitors",
        help="List available display monitors",
    )
    list_monitors_parser.set_defaults(func=run_list_monitors)

    list_devices_parser = subparsers.add_parser(
        "list-devices",
        help="List available audio and MIDI devices",
    )
    list_devices_parser.set_defaults(func=run_list_devices)

    list_modules_parser = subparsers.add_parser(
        "list-modules",
        help="List discoverable AV modules and metadata summaries",
    )
    list_modules_parser.add_argument("--json", action="store_true", help="Output full ModuleSpec JSON")
    list_modules_parser.add_argument(
        "--tag",
        action="append",
        default=[],
        help="Filter by tag (repeatable)",
    )
    list_modules_parser.add_argument(
        "--category",
        default=None,
        help="Filter by module category",
    )
    list_modules_parser.set_defaults(func=run_list_modules)

    describe_parser = subparsers.add_parser(
        "describe",
        help="Show full metadata for a single module",
    )
    describe_parser.add_argument("module_name", help="Module class name (e.g. FeedbackModule)")
    describe_parser.add_argument("--json", action="store_true", help="Output as JSON")
    describe_parser.set_defaults(func=run_describe)

    live_parser = subparsers.add_parser(
        "live",
        help="Launch a patch with TUI control surface, file watching, and hot reload",
    )
    live_parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Patch module path or file (defaults to .oblique/repl_patch.py)",
    )
    live_parser.add_argument("--width", type=int, default=800)
    live_parser.add_argument("--height", type=int, default=600)
    live_parser.add_argument("--fps", type=int, default=60)
    live_parser.add_argument("--monitor", type=int, default=None, help="Monitor index to open window on (0-based)")
    live_parser.add_argument(
        "--hot-reload-shaders",
        action="store_true",
        default=True,
        help="Reload GLSL shaders when files change (default: on)",
    )
    live_parser.add_argument(
        "--no-hot-reload-shaders",
        dest="hot_reload_shaders",
        action="store_false",
    )
    live_parser.add_argument(
        "--hot-reload-python",
        action="store_true",
        default=True,
        help="Reload the patch module on file change (default: on)",
    )
    live_parser.add_argument(
        "--no-hot-reload-python",
        dest="hot_reload_python",
        action="store_false",
    )
    live_parser.add_argument("--log-level", default="INFO")
    live_parser.add_argument("--log-file", default=None)
    live_parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable shader/uniform contract mismatch warnings",
    )
    live_parser.add_argument("--dry-run", action="store_true")
    live_parser.set_defaults(func=run_live)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point."""

    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return ExitCode.USAGE

    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())


def _read_repl_template() -> str:
    """Return the default REPL template source bundled with the package."""

    template_path = resolve_asset_path("core/default_repl_template.py")
    if not template_path.exists():
        raise CliError(
            cause="REPL template file is missing from the installation.",
            hint="Reinstall Oblique so package data such as oblique/core/default_repl_template.py is available.",
            exit_code=ExitCode.IO,
        )
    return template_path.read_text(encoding="utf-8")
