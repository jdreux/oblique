"""Entry point for ``oblique live`` — TUI control surface + file watching.

Runs the GLFW render window on the main thread and spawns a Textual TUI
in a subprocess for parameter sliders, telemetry, and log output.
"""

from __future__ import annotations

import argparse
import os
import resource
import sys
import threading
from pathlib import Path

from oblique.cli import add_render_size_arguments
from oblique.core.errors import ObliqueError, format_error
from oblique.core.logger import configure_logging, error, info, set_log_sink, warning
from oblique.core.oblique_engine import ObliqueEngine, startup_render_size
from oblique.core.patch_loader import load_patch, unload_patch
from oblique.core.runner import StepResult
from oblique.toolkit.registry import KeyValue


def _peak_memory() -> str:
    """The most memory the process has held, in MB, as the control panel shows it."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS, KB elsewhere
    return f"{peak / (1024 * 1024 if sys.platform == 'darwin' else 1024):.1f}"


def main() -> None:  # noqa: C901
    parser = argparse.ArgumentParser(description="Oblique live mode")
    parser.add_argument("patch_path", help="Patch module path or .py file")
    parser.add_argument("patch_function", help="Patch factory function name")
    parser.add_argument("--width", type=int, default=800)
    parser.add_argument("--height", type=int, default=600)
    add_render_size_arguments(parser)
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--hot-reload-shaders", action="store_true", default=True)
    parser.add_argument("--no-hot-reload-shaders", dest="hot_reload_shaders", action="store_false")
    parser.add_argument("--hot-reload-python", action="store_true", default=True)
    parser.add_argument("--no-hot-reload-python", dest="hot_reload_python", action="store_false")
    parser.add_argument("--monitor", type=int, default=None)
    parser.add_argument("--no-vsync", dest="vsync", action="store_false")
    parser.add_argument("--av-offset-ms", type=float, default=None)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--log-file", default=None)
    parser.add_argument("--set", action=KeyValue, default={}, metavar="KEY=VALUE")

    args = parser.parse_args()

    configure_logging(
        level=args.log_level,
        log_to_file=args.log_file is not None,
        log_file_path=args.log_file,
        log_to_console=False,  # TUI owns the terminal
    )

    # -- Live control infrastructure ------------------------------------------
    from oblique.core.control_subprocess import spawn_control_tui
    from oblique.core.live_helpers import (
        make_controls_fn,
        make_midi_learn_fn,
        make_midi_map_fn,
        make_set_scene_fn,
        make_slider_fn,
    )
    from oblique.core.midi_mapper import MidiMapper
    from oblique.core.param_store import ParamStore, set_active_store

    store = ParamStore()
    set_active_store(store)
    midi_mapper = MidiMapper(store)

    # Save a tty fd for terminal reset on exit (before stdout gets redirected)
    try:
        _tty_reset_fd = os.open("/dev/tty", os.O_WRONLY)
    except OSError:
        _tty_reset_fd = -1

    # Spawn TUI subprocess (must happen before stdout is redirected)
    bridge, tui_process = spawn_control_tui(store)

    # Wire on_change so MIDI/code param changes forward to TUI
    store._on_change = bridge.send_param_update

    # Forward log messages to TUI
    set_log_sink(bridge.send_log)

    # Build helpers and wire them into the importable live_api module
    controls_fn = make_controls_fn(store, bridge)
    slider_fn = make_slider_fn(store, bridge)
    midi_learn_fn = make_midi_learn_fn(midi_mapper)
    midi_map_fn = make_midi_map_fn(midi_mapper)

    from oblique.core.live_api import _wire as _wire_live_api

    _wire_live_api(
        store,
        controls_fn,
        slider_fn,
        midi_learn_fn,
        midi_map_fn,
        chart_fn=bridge.send_chart_data,
    )

    # Load patch
    patch_ref = f"{args.patch_path}:{args.patch_function}"
    try:
        size = startup_render_size(args.width, args.height, args.monitor, args.pixel_density, args.render_scale)
        with store.rebuild():
            loaded = load_patch(patch_ref, *size)
        patch = loaded.patch
        store.apply(args.set)
    except Exception as exc:
        message = format_error(exc) if isinstance(exc, ObliqueError) else str(exc)
        error(f"Failed to load patch: {message}")
        bridge.send_log("ERROR", f"Failed to load patch: {message}")
        bridge.close()
        tui_process.terminate()
        set_active_store(None)
        raise

    # TUI owns the terminal — silence the parent's stdout/stderr so stray
    # prints from patches or libraries don't corrupt the TUI.
    # This is done AFTER patch loading so that load errors are visible.
    _devnull = open(os.devnull, "w")
    _streams = (sys.stdout, sys.stderr)
    sys.stdout = _devnull
    sys.stderr = _devnull

    module_file: Path = loaded.file

    # Create engine
    engine = ObliqueEngine(
        patch=patch,
        width=args.width,
        height=args.height,
        target_fps=args.fps,
        hot_reload_shaders=args.hot_reload_shaders,
        monitor=args.monitor,
        pixel_density=args.pixel_density,
        render_scale=args.render_scale,
        vsync=args.vsync,
        av_offset_ms=args.av_offset_ms,
    )

    make_set_scene_fn([engine])

    # Send initial status to TUI
    bridge.send_status(
        {
            "patch": args.patch_path,
            "shaders": args.hot_reload_shaders,
            "python": args.hot_reload_python,
        }
    )

    # Send initial params snapshot
    bridge.send_params_snapshot()

    # -- File watchers --------------------------------------------------------
    python_watcher_stop = threading.Event()
    reload_requested = threading.Event()
    python_watcher_thread = None

    if args.hot_reload_python and module_file.is_file():
        info(f"Watching {module_file} for Python changes")

        def watch_python_patch() -> None:
            try:
                last_mtime = module_file.stat().st_mtime
            except FileNotFoundError:
                last_mtime = 0.0
            while not python_watcher_stop.wait(0.5):
                try:
                    current_mtime = module_file.stat().st_mtime
                except FileNotFoundError:
                    continue
                if current_mtime <= last_mtime:
                    continue
                last_mtime = current_mtime
                reload_requested.set()
                info("Patch file change detected; reload queued")

        python_watcher_thread = threading.Thread(target=watch_python_patch, daemon=True)
        python_watcher_thread.start()

    # -- Work around each frame ------------------------------------------------
    tui_dead = False

    def before_frame() -> None:
        nonlocal tui_dead
        # Poll IPC from TUI — graceful degradation if TUI dies
        if not tui_dead and tui_process.poll() is not None:
            tui_dead = True
            bridge._closed = True
            warning("TUI subprocess exited — render continues without control surface")

        signal = None if tui_dead else bridge.poll_incoming()
        if signal == "quit":
            engine.stop()
            return
        if signal == "reload" or reload_requested.is_set():
            reload_requested.clear()
            reload_patch()
        midi_mapper.poll()

    def reload_patch() -> None:
        try:
            unload_patch(patch_ref)
            with store.rebuild():  # values set by hand stay
                patch = load_patch(patch_ref, *engine.runner.size).patch
            engine.runner.patch = patch
            info("Patch reloaded successfully")
        except Exception as e:
            message = format_error(e) if isinstance(e, ObliqueError) else str(e)
            error(f"Failed to reload patch: {message}")
        bridge.send_params_snapshot()  # also after a failure, as controls() may have sent half of one

    def after_frame(result: StepResult) -> None:
        stats = engine.get_performance_stats()
        stats["frame_count"] = result.frame.index + 1
        stats["runtime"] = result.frame.t
        stats["memory"] = _peak_memory()
        stats["interval_p50_ms"] = result.stats.interval_p50_ms
        stats["interval_p99_ms"] = result.stats.interval_p99_ms
        stats["dropped"] = result.stats.dropped
        stats["audio_lag_ms"] = result.stats.audio_lag_ms
        bridge.send_telemetry(stats)

    try:
        info(f"Starting Oblique live mode with patch {args.patch_path}")
        engine.run(before_frame, after_frame)
    finally:
        set_log_sink(None)
        set_active_store(None)
        python_watcher_stop.set()
        if python_watcher_thread is not None:
            python_watcher_thread.join(timeout=1.0)
        bridge.close()
        if tui_process.poll() is None:
            tui_process.terminate()
            try:
                tui_process.wait(timeout=2.0)
            except Exception:
                tui_process.kill()
        sys.stdout, sys.stderr = _streams  # so a failure of this run can be reported

        # Restore terminal in case the TUI subprocess died without cleanup
        from oblique.core.control_subprocess import _TERMINAL_RESET

        try:
            os.system("stty sane 2>/dev/null")
            if _tty_reset_fd >= 0:
                os.write(_tty_reset_fd, _TERMINAL_RESET.encode())
                os.close(_tty_reset_fd)
        except Exception:
            pass

        # Surface TUI crash log if the subprocess died
        from oblique.core.control_subprocess import CRASH_LOG

        if os.path.exists(CRASH_LOG):
            try:
                with open(CRASH_LOG) as f:
                    crash = f.read().strip()
                if crash:
                    msg = f"\n--- TUI subprocess crashed ---\n{crash}\n(crash log: {CRASH_LOG})\n"
                    if _tty_reset_fd >= 0:
                        # tty fd already closed above, reopen
                        try:
                            fd = os.open("/dev/tty", os.O_WRONLY)
                            os.write(fd, msg.encode())
                            os.close(fd)
                        except OSError:
                            pass
            except Exception:
                pass


if __name__ == "__main__":
    main()
