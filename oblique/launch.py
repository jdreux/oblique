"""What ``oblique start``, ``live`` and ``calibrate`` do once their command line is parsed."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from oblique.core.errors import ObliqueError
from oblique.core.logger import configure_logging, info
from oblique.core.paths import resolve_asset_path
from oblique.toolkit.results import Result

if TYPE_CHECKING:
    from oblique.core.calibrate import CalibrationResult

REPL_SANDBOX_DIR_NAME = ".oblique"
REPL_FUNCTION = "temp_patch"


@dataclass
class LaunchPlan(Result):
    """The resolved configuration of a window. Its text form is shown by ``--dry-run``."""

    patch: str
    width: int
    height: int
    fps: int
    monitor: int | str | None
    hot_reload_shaders: bool
    hot_reload_python: bool
    log_level: str
    log_file: str | None
    live: bool  # the control surface of 'oblique live'
    vsync: bool = True
    av_offset_ms: float | None = None  # None: what is stored for the sound output
    pixel_density: int | str = 1
    render_scale: float = 1.0
    control: bool = True  # the control socket
    values: dict[str, float] = field(default_factory=dict)  # from --set and --params
    fullscreen: bool = False
    midi: str = "all"  # the MIDI inputs: all, none or part of a name
    preset: str | None = None  # loaded before the values
    with_agent: bool = False  # an agent may change the show
    audio_required: bool = False  # a missing sound device ends the start
    light_path: bool = False  # open the page of the light path

    def summary(self) -> str:
        shaders = "enabled" if self.hot_reload_shaders else "disabled"
        vsync = "" if self.vsync else ", vsync off"
        size = f"Pixel density: {self.pixel_density}, render scale: {self.render_scale}"
        if self.live:
            lines = [
                f"Patch module: {self.patch}",
                f"Resolution: {self.width}x{self.height}",
                size,
                f"FPS: {self.fps}{vsync}",
                f"Shader hot reload: {shaders}",
                f"Python hot reload: {'enabled' if self.hot_reload_python else 'disabled'}",
                "TUI control surface: enabled",
            ]
        else:
            log_file = f" file={self.log_file}" if self.log_file else ""
            lines = [
                f"Patch: {self.patch}",
                f"Window: {self.width}x{self.height} @ {self.fps} fps{vsync}",
                size,
                f"Monitor: {self.monitor if self.monitor is not None else 'default'}",
                f"Logging: level={self.log_level}{log_file}",
                f"Shader hot reload: {shaders}",
            ]
        if self.fullscreen:
            where = self.monitor if self.monitor is not None else "primary"
            lines.append(f"Fullscreen: monitor {where}")
        if self.av_offset_ms is not None:
            lines.append(f"Audio/video offset: {self.av_offset_ms:+g} ms")
        if not self.control:
            lines.append("Control socket: disabled")
        flags = {"Agent: may change the show": self.with_agent, "Light path: opens in the browser": self.light_path}
        lines += [line for line, on in flags.items() if on]
        if self.midi != "all":
            lines.append(f"MIDI inputs: {self.midi}")
        if self.audio_required:
            lines.append("Audio device: required")
        if self.preset is not None:
            lines.append(f"Preset: {self.preset}")
        if self.values:
            lines.append("Values: " + ", ".join(f"{key}={value:g}" for key, value in self.values.items()))
        return "\n".join(lines)


def _plan(  # type: ignore[no-untyped-def]
    set: dict[str, float] | None = None, params: str | None = None, **options
) -> LaunchPlan:
    from oblique.core.param_store import merge_values

    return LaunchPlan(values=merge_values(set, params), **options)


def plan_start(target: str | None, extra_target: str | None, *, hot_reload_python: bool, **options) -> LaunchPlan:  # type: ignore[no-untyped-def]
    """Resolve ``oblique start``. ``start repl`` is the old name of ``oblique live``."""
    if target == "repl":
        sys.stderr.write("WARNING: 'oblique start repl' is deprecated. Use 'oblique live' instead.\n")
        return plan_live(extra_target, hot_reload_python=hot_reload_python, **options)
    if target is None:
        raise ObliqueError(
            "USAGE_ERROR",
            "No patch was provided to 'oblique start'.",
            "Pass a module path like 'projects.demo.demo_audio_file' or a patch file path.",
        )
    if extra_target is not None:
        raise ObliqueError(
            "USAGE_ERROR",
            "Unexpected extra positional argument provided to 'oblique start'.",
            "Use 'oblique start <patch>', or 'oblique live <patch>' for the control surface.",
        )
    if hot_reload_python:
        raise ObliqueError(
            "USAGE_ERROR",
            "'oblique start' cannot reload Python.",
            "Use 'oblique live <patch>'.",
        )
    return _plan(patch=target, hot_reload_python=False, live=False, **options)


def plan_live(target: str | None, **options) -> LaunchPlan:  # type: ignore[no-untyped-def]
    """Resolve ``oblique live``. Without a patch it opens the sandbox patch, made if missing."""
    from oblique.core.patch_loader import load_module, parse_patch_reference

    if target is None:
        module, _, _ = ensure_repl_template()
        patch = f"{module}:{REPL_FUNCTION}"
    else:
        reference = parse_patch_reference(target)
        load_module(reference)  # fail here, before the control surface takes the terminal
        patch = f"{reference.source}:{reference.function_name}"
    return _plan(patch=patch, live=True, **options)


def launch(plan: LaunchPlan) -> None:
    """Open the window and run until it closes."""
    if plan.live:
        _run_live(plan)
    else:
        _run_engine(plan)


def calibrate(monitor: int | None, log_level: str) -> CalibrationResult:
    """Run ``oblique calibrate``."""
    from oblique.core.calibrate import run_calibration

    configure_logging(log_level, log_to_file=False)
    return run_calibration(monitor)


def _run_engine(plan: LaunchPlan) -> None:
    from oblique.control.show import Show
    from oblique.core.oblique_engine import ObliqueEngine, startup_render_size

    configure_logging(plan.log_level, log_to_file=plan.log_file is not None, log_file_path=plan.log_file)
    info(plan.summary())
    size = startup_render_size(
        plan.width, plan.height, plan.monitor, plan.pixel_density, plan.render_scale, plan.fullscreen
    )
    options = {"control": plan.control, "midi": plan.midi, "audio_required": plan.audio_required}
    with Show(plan.patch, **options, agent=plan.with_agent, light_path=plan.light_path) as show:
        loaded = show.load(size, plan.values, plan.preset)
        engine = ObliqueEngine(
            patch=loaded.patch,
            width=plan.width,
            height=plan.height,
            target_fps=plan.fps,
            monitor=plan.monitor,
            vsync=plan.vsync,
            av_offset_ms=plan.av_offset_ms,
            pixel_density=plan.pixel_density,
            render_scale=plan.render_scale,
            fullscreen=plan.fullscreen,
        )
        try:
            show.run(engine, shaders=plan.hot_reload_shaders)
        except KeyboardInterrupt:
            info("Shutting down…")


def _run_live(plan: LaunchPlan) -> None:
    from oblique import live

    module, _, function = plan.patch.rpartition(":")
    arguments = ["live", module, function]
    arguments += ["--width", str(plan.width), "--height", str(plan.height), "--fps", str(plan.fps)]
    arguments += ["--pixel-density", str(plan.pixel_density), "--render-scale", str(plan.render_scale)]
    arguments += ["--log-level", plan.log_level, f"--midi={plan.midi}"]
    if plan.log_file:
        arguments += ["--log-file", plan.log_file]
    if plan.monitor is not None:
        arguments += ["--monitor", str(plan.monitor)]
    if plan.fullscreen:
        arguments.append("--fullscreen")
    if not plan.hot_reload_shaders:
        arguments.append("--no-hot-reload-shaders")
    if not plan.hot_reload_python:
        arguments.append("--no-hot-reload-python")
    if not plan.vsync:
        arguments.append("--no-vsync")
    arguments += [] if plan.control else ["--no-control"]
    arguments += ["--with-agent"] if plan.with_agent else []
    arguments += ["--path"] if plan.light_path else []
    arguments += ["--audio-required"] if plan.audio_required else []
    if plan.av_offset_ms is not None:
        arguments.append(f"--av-offset-ms={plan.av_offset_ms}")
    arguments += [] if plan.preset is None else [f"--preset={plan.preset}"]
    for key, value in plan.values.items():
        arguments += ["--set", f"{key}={value!r}"]

    original = sys.argv
    sys.argv = arguments
    try:
        live.main()
    finally:
        sys.argv = original


def ensure_repl_template() -> tuple[str, Path, bool]:
    """Ensure the sandbox patch exists. Return its module name, its path and whether it was made now."""
    override = os.environ.get("OBLIQUE_REPL_DIR")
    folder = Path(override).expanduser() if override else Path.cwd() / REPL_SANDBOX_DIR_NAME
    target = folder / "repl_patch.py"
    if target.is_dir():
        raise ObliqueError(
            "IO_ERROR",
            f"REPL template path '{target}' is a directory.",
            "Remove the directory or set OBLIQUE_REPL_DIR to a writable location.",
        )
    created = not target.exists()
    if created:
        template = resolve_asset_path("core/default_repl_template.py")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError as exc:
            raise ObliqueError(
                "IO_ERROR",
                f"Unable to write REPL template to '{target}': {exc}",
                "Check filesystem permissions or available disk space.",
            ) from exc

    path = str(folder.resolve())
    if path not in sys.path:
        sys.path.insert(0, path)
    return "repl_patch", target, created
