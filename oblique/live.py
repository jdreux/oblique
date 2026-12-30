"""Entry point for ``oblique live`` — TUI control surface + file watching.

Runs the GLFW render window on the main thread and spawns a Textual TUI
in a subprocess, a client of the control socket, for parameter sliders, status and log output.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys

from oblique.cli import add_monitor_arguments, add_render_size_arguments
from oblique.core.errors import ObliqueError, format_error
from oblique.core.logger import configure_logging, error, info, warning
from oblique.core.oblique_engine import ObliqueEngine, check_monitor, startup_render_size
from oblique.toolkit.registry import KeyValue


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
    add_monitor_arguments(parser)
    parser.add_argument("--no-vsync", dest="vsync", action="store_false")
    parser.add_argument("--no-control", dest="control", action="store_false")
    parser.add_argument("--with-agent", action="store_true")
    parser.add_argument("--path", dest="light_path", action="store_true")
    parser.add_argument("--midi", default="all")
    parser.add_argument("--audio-required", action="store_true")
    parser.add_argument("--av-offset-ms", type=float, default=None)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--log-file", default=None)
    parser.add_argument("--set", action=KeyValue, default={}, metavar="KEY=VALUE")

    parser.add_argument("--preset", default=None)

    args = parser.parse_args()

    configure_logging(
        level=args.log_level,
        log_to_file=args.log_file is not None,
        log_file_path=args.log_file,
        log_to_console=not args.control,  # otherwise the TUI owns the terminal
    )

    if args.monitor is not None or args.fullscreen:
        check_monitor(args.monitor)  # fail before the control surface takes the terminal

    # -- Live control infrastructure ------------------------------------------
    from oblique.control.show import Show
    from oblique.core.control_subprocess import CRASH_LOG, spawn_panel

    show = Show(
        f"{args.patch_path}:{args.patch_function}",
        control=args.control,
        midi=args.midi,
        audio_required=args.audio_required,
        agent=args.with_agent,
        light_path=args.light_path,
    )

    # Save a tty fd for terminal reset on exit (before stdout gets redirected)
    try:
        _tty_reset_fd = os.open("/dev/tty", os.O_WRONLY)
    except OSError:
        _tty_reset_fd = -1

    # The panel is a client of the control socket, so there is none without it. It must be
    # started before stdout is redirected.
    tui_process = None
    if args.control:
        with contextlib.suppress(OSError):
            os.unlink(CRASH_LOG)  # of an earlier run
        tui_process = spawn_panel(os.getpid())
    else:
        warning("--no-control: no control socket, and so no panel")

    # Load patch
    show.__enter__()
    try:
        size = startup_render_size(
            args.width, args.height, args.monitor, args.pixel_density, args.render_scale, args.fullscreen
        )
        loaded = show.load(size, args.set, args.preset)
    except Exception as exc:
        message = format_error(exc) if isinstance(exc, ObliqueError) else str(exc)
        _end_panel(tui_process, _tty_reset_fd)
        error(f"Failed to load patch: {message}")
        show.close()
        raise

    # TUI owns the terminal — silence the parent's stdout/stderr so stray
    # prints from patches or libraries don't corrupt the TUI.
    # This is done AFTER patch loading so that load errors are visible.
    _streams = (sys.stdout, sys.stderr)
    if tui_process is not None:
        sys.stdout = sys.stderr = open(os.devnull, "w")

    # Create engine
    engine = ObliqueEngine(
        patch=loaded.patch,
        width=args.width,
        height=args.height,
        target_fps=args.fps,
        monitor=args.monitor,
        pixel_density=args.pixel_density,
        render_scale=args.render_scale,
        vsync=args.vsync,
        av_offset_ms=args.av_offset_ms,
        fullscreen=args.fullscreen,
    )

    # -- Work around each frame ------------------------------------------------
    tui_dead = False

    def watch_panel(dt: float) -> None:
        nonlocal tui_dead
        if not tui_dead and tui_process.poll() is not None:
            tui_dead = True
            warning("TUI subprocess exited — render continues without control surface")

    if tui_process is not None:
        show.on_frame(watch_panel)

    try:
        info(f"Starting Oblique live mode with patch {args.patch_path}")
        show.run(engine, python=args.hot_reload_python, shaders=args.hot_reload_shaders)
    finally:
        show.close()
        sys.stdout, sys.stderr = _streams  # so a failure of this run can be reported
        _end_panel(tui_process, _tty_reset_fd)


def _end_panel(process: subprocess.Popen | None, tty: int) -> None:
    """End the panel, give the terminal back to the shell, and say if the panel crashed."""
    if process is None:
        return
    from oblique.core.control_subprocess import _TERMINAL_RESET, CRASH_LOG

    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            process.kill()
    try:
        os.system("stty sane 2>/dev/null")
        if tty >= 0:
            os.write(tty, _TERMINAL_RESET.encode())
        with open(CRASH_LOG) as file:
            crash = file.read().strip()
        if crash and tty >= 0:
            os.write(tty, f"\n--- TUI subprocess crashed ---\n{crash}\n(crash log: {CRASH_LOG})\n".encode())
    except OSError:
        pass
    finally:
        if tty >= 0:
            os.close(tty)


if __name__ == "__main__":
    main()
