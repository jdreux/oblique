"""The ``oblique`` command: parse the arguments, call a function, print its result.

Every command but ``start``, ``live``, ``calibrate``, ``ctl``, ``panel``, ``path`` and ``mcp`` comes from the table in
:mod:`oblique.toolkit.registry`.
Nothing here may import the graphics stack: a command loads what it needs when it runs.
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
import functools
import json
import math
import sys
import traceback
from collections.abc import Sequence
from typing import NoReturn

from oblique import launch, toolkit  # noqa: F401  (importing the toolkit fills its table)
from oblique.core.errors import ExitCode, ObliqueError, as_oblique_error, format_error
from oblique.core.logger import configure_logging
from oblique.toolkit.registry import SHARED_DOCS, Command, KeyValue, all_commands, call


def report_error(exc: Exception, args: argparse.Namespace) -> ExitCode:
    """Print any failure of a command and return its exit code."""
    err = as_oblique_error(exc, args.debug)
    if args.debug:
        traceback.print_exception(exc, file=sys.stderr)
    if args.json:
        print(json.dumps({"ok": False, "error": err.to_dict()}, default=str))
    else:
        sys.stderr.write(format_error(err) + "\n")
    return err.exit_code


def run_command(command: Command, args: argparse.Namespace) -> int:
    """Run a command of the table."""
    # Standard output carries only the result, so logs and patch chatter go to standard error.
    with contextlib.redirect_stdout(sys.stderr):
        configure_logging(level=args.log_level, log_to_file=False)
        outcome = call(command.func, command.arguments(args), debug=args.debug)
    print(json.dumps(outcome.envelope(), indent=2) if args.json else outcome.result.summary())
    return getattr(outcome.result, "exit_code", 0)  # not 0 for a check that failed


def run_mcp(args: argparse.Namespace) -> None:
    """Run ``mcp``. Standard output is the protocol's, so nothing is printed."""
    from oblique import mcp_server

    mcp_server.serve(
        args.workdir, log_level=args.log_level, allow_live_control=args.allow_live_control, time_limit=args.time_limit
    )


def run_ctl(args: argparse.Namespace) -> None:
    """Run ``ctl``. ``subscribe`` prints events, one per line, until interrupted or the show ends."""
    from oblique.control import ctl

    if args.list:
        result = ctl.list_sessions()
    elif args.method == "subscribe":
        try:
            for event in ctl.follow(args.arguments, args.session):
                print(json.dumps(event.to_dict()) if args.json else event.summary(), flush=True)
        except BrokenPipeError:  # as from '| head'; what Python still flushes on exit must go somewhere
            _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        return
    else:
        result = ctl.call(args.method, args.arguments, args.session, args.role)
    print(
        json.dumps({"ok": True, "result": result.to_dict(), "warnings": []}, indent=2)
        if args.json
        else result.summary()
    )


def run_panel(args: argparse.Namespace) -> None:
    """Run ``panel``."""
    from oblique.core import control_tui

    control_tui.run_panel(args.session)


def run_path(args: argparse.Namespace) -> None:
    """Run ``path``."""
    from oblique.path_ui.moments import Moments
    from oblique.path_ui.server import serve, serve_show

    if args.patch is None:
        configure_logging(level=args.log_level, log_to_file=False)
        serve_show(args.session or "latest", port=args.port, browser=args.browser)
        return
    if args.session is not None:
        raise ObliqueError("USAGE_ERROR", "Give a patch or --session, not both.", "Without a patch it follows a show.")
    if args.t is not None and not args.t >= 0:
        raise ObliqueError("USAGE_ERROR", f"--t must be >= 0, got {args.t}.")
    configure_logging(level=args.log_level, log_to_file=False)
    values = getattr(args, "set", None)
    if args.stills:
        size = {"width": args.width or 960, "height": args.height or 540}
        moments = Moments(args.patch, **size, audio=args.audio, set=values, params=args.params, preset=args.preset)
        serve(moments, t=8.0 if args.t is None else args.t, port=args.port, browser=args.browser)
        return
    from oblique.core.param_store import merge_values
    from oblique.path_ui.play import play_patch

    play_patch(
        args.patch,
        size=(args.width or 1920, args.height or 1080),
        t=args.t or 0.0,
        audio=args.audio,
        values=merge_values(values, args.params),
        preset=args.preset,
        midi=args.midi,
        browser=args.browser,
    )


def run_window(args: argparse.Namespace) -> None:
    """Run ``start`` or ``live``."""
    options = {name: value for name, value in vars(args).items() if name not in _NOT_FOR_LAUNCH}
    # The control surface of live needs the real standard output.
    guard = args.json and (args.dry_run or args.command == "start")
    with contextlib.redirect_stdout(sys.stderr) if guard else contextlib.nullcontext():
        plan = launch.plan_start(**options) if args.command == "start" else launch.plan_live(**options)
        if not args.dry_run:
            if args.debug:
                from oblique.core.renderer import set_debug_mode

                set_debug_mode(True)
            launch.launch(plan)
    if args.json:
        print(json.dumps({"ok": True, "result": plan.to_dict(), "warnings": []}, indent=2))
    elif args.dry_run:
        print(plan.summary())


_NOT_FOR_LAUNCH = {"command", "func", "json", "debug", "dry_run"}


class _Parser(argparse.ArgumentParser):
    """With ``--json``, a bad command line raises, so that it too is reported as JSON."""

    json_requested = False

    def parse_args(self, args=None, namespace=None):  # type: ignore[no-untyped-def, override]
        _Parser.json_requested = "--json" in (args or [])
        return super().parse_args(args, namespace)

    def error(self, message: str) -> NoReturn:
        if _Parser.json_requested:
            raise ObliqueError("USAGE_ERROR", message, f"See '{self.prog} --help'.")
        super().error(message)


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level argument parser."""

    parser = _Parser(prog="oblique", description="Oblique, a shader-driven audiovisual synthesizer.")
    json_help = "Print one JSON object on standard output, the result or the error; logs go to standard error"
    debug_help = "Print the traceback of a failure and report shader/uniform mismatches"
    parser.add_argument("--json", action="store_true", help=json_help)
    parser.add_argument("--debug", action="store_true", help=debug_help)

    # The same two flags after the command name. SUPPRESS keeps a value given before it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=json_help)
    common.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help=debug_help)

    subparsers = parser.add_subparsers(dest="command", metavar="command")
    subparsers.required = True
    add_parser = functools.partial(subparsers.add_parser, parents=[common])

    start_parser = add_parser("start", help="Launch a patch in a window")
    start_parser.add_argument("target", nargs="?", help="Patch module path or patch file")
    _add_window_arguments(start_parser, hot_reload=False)

    live_parser = add_parser("live", help="Launch a patch with TUI control surface, file watching, and hot reload")
    live_parser.add_argument("target", nargs="?", help="Patch module path or file (defaults to .oblique/repl_patch.py)")
    _add_window_arguments(live_parser, hot_reload=True)

    calibrate_help = "Line a flash up with a click and store the offset for the sound output"
    calibrate_parser = add_parser("calibrate", help=calibrate_help, description=calibrate_help)
    calibrate_parser.add_argument("--monitor", type=int, default=None, help="Monitor index to open window on (0-based)")
    calibrate_parser.add_argument("--log-level", default="INFO")
    calibrate_parser.set_defaults(func=run_calibrate)

    ctl_parser = add_parser(
        "ctl",
        help="Read and steer a running show ('ctl --list' shows them)",
        description="Call a method of a running 'oblique start' or 'oblique live'. docs/control-protocol.md "
        "describes the methods.",
        epilog="examples: oblique ctl params.set key=umbra.intensity value=0.8 ramp_s=2    "
        "oblique ctl frame.grab path=now.png    oblique ctl subscribe events=status,error",
    )
    ctl_parser.add_argument("method", nargs="?", help="Such as hello, params.list, params.set or frame.grab")
    ctl_parser.add_argument(
        "arguments",
        nargs="*",
        metavar="key=value",
        help="Parameters of the method. A value is read as JSON if it is valid JSON, else as text",
    )
    ctl_parser.add_argument(
        "--session", metavar="PID", default="latest", help="Process id of the show (default: the one started last)"
    )
    ctl_parser.add_argument("--list", action="store_true", help="List the running shows")
    ctl_parser.add_argument(
        "--as",
        dest="role",
        choices=("artist", "agent", "watch"),
        default="artist",
        help="Who is calling. An agent uses agent, which works on a show opened with --with-agent, or watch "
        "(default: artist, who may do everything)",
    )
    ctl_parser.set_defaults(func=run_ctl)

    panel_help = "Open the terminal panel of a running show"
    panel_parser = add_parser(
        "panel",
        help=panel_help,
        description=f"{panel_help}: sliders, status and log of an 'oblique start' or 'oblique live'. "
        "Keys: q quits the show, ctrl+q only the panel, r reloads, / filters.",
    )
    panel_parser.add_argument(
        "--session",
        metavar="PID",
        default="latest",
        help="Process id of the show (default: the one started last, and the next one when it ends)",
    )
    panel_parser.set_defaults(func=run_panel)

    path_help = "Open the light path of a patch in the browser: what each module adds"
    path_parser = add_parser(
        "path",
        help=path_help,
        description=f"{path_help}. The page is served to this computer only, until Ctrl-C.",
    )
    path_parser.add_argument(
        "patch", nargs="?", help="The patch to play, without a window (default: follow the running show)"
    )
    path_parser.add_argument(
        "--session", metavar="PID", default=None, help="Process id of the show to follow (default: the last started)"
    )
    path_parser.add_argument(
        "--stills", action="store_true", help="Do not play the patch: draw one moment at a time, however slow it is"
    )
    path_parser.add_argument("--t", type=float, default=None, help="Where to begin, in seconds (default: 0; stills: 8)")
    path_parser.add_argument("--audio", default="patch", help=SHARED_DOCS["audio"])
    path_parser.add_argument(
        "--width", type=int, default=None, help="Full width of the patch, in pixels (default: 1920; stills: 960)"
    )
    path_parser.add_argument(
        "--height", type=int, default=None, help="Full height of the patch, in pixels (default: 1080; stills: 540)"
    )
    path_parser.add_argument("--midi", metavar="NAME", default="all", help="MIDI inputs: part of a name, all or none")
    path_parser.add_argument(
        "--set", action=KeyValue, default=argparse.SUPPRESS, metavar="KEY=VALUE", help=SHARED_DOCS["set"]
    )
    path_parser.add_argument("--params", default=None, help=SHARED_DOCS["params"])
    path_parser.add_argument("--preset", metavar="NAME", default=None, help=SHARED_DOCS["preset"])
    path_parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Port of the page, with --stills or a running show (default: any that is free)",
    )
    path_parser.add_argument(
        "--no-browser", dest="browser", action="store_false", help="Only print the link, do not open it"
    )
    path_parser.add_argument("--log-level", default="WARNING", help="Lowest level logged (default: WARNING)")
    path_parser.set_defaults(func=run_path)

    mcp_parser = add_parser("mcp", help="Serve the tools to an MCP client on standard input and output")
    mcp_parser.add_argument(
        "--workdir", default=".", help="Folder of the session; no path outside it is accepted (default: .)"
    )
    mcp_parser.add_argument("--log-level", default="WARNING", help="Lowest level logged (default: WARNING)")
    mcp_parser.add_argument(
        "--allow-live-control",
        action="store_true",
        help="Let the live_* tools change running shows, and start and stop their own",
    )
    mcp_parser.add_argument(
        "--time-limit",
        type=float,
        default=600.0,
        metavar="SECONDS",
        help="Longest that one call may take before it is ended (default: 600)",
    )
    mcp_parser.set_defaults(func=run_mcp)

    for command in all_commands():
        command_parser = add_parser(command.name, help=command.summary, description=command.summary)
        command.add_arguments(command_parser)
        command_parser.add_argument("--log-level", default="WARNING", help="Lowest level logged (default: WARNING)")
        command_parser.set_defaults(func=functools.partial(run_command, command))
    return parser


def _pixel_density(text: str) -> int | str:
    return text if text == "auto" else int(text)


def _render_scale(text: str) -> float:
    scale = float(text)
    if not 0.25 <= scale <= 1.0:
        raise argparse.ArgumentTypeError(f"must be from 0.25 to 1.0, got {text}")
    return scale


def add_render_size_arguments(parser: argparse.ArgumentParser) -> None:
    """The flags of ``start`` and ``live`` that set how many pixels are drawn."""
    parser.add_argument(
        "--pixel-density",
        type=_pixel_density,
        choices=("auto", 1, 2),
        default=1,
        help="Pixels drawn per window pixel; 'auto' follows the screen, 2 on Retina (default: 1)",
    )
    parser.add_argument(
        "--render-scale",
        type=_render_scale,
        default=1.0,
        help="Factor from 0.25 to 1.0 on the size that is drawn (default: 1.0)",
    )


def _monitor(text: str) -> int | str:
    return int(text) if text.isdecimal() else text


def add_monitor_arguments(parser: argparse.ArgumentParser) -> None:
    """The flags of ``start`` and ``live`` that place the output window."""
    parser.add_argument(
        "--monitor",
        type=_monitor,
        default=None,
        metavar="INDEX|NAME",
        help="Monitor to show on: its index (0-based) or part of its name (default: the primary one)",
    )
    parser.add_argument(
        "--fullscreen",
        action="store_true",
        help="Fill that monitor at its current video mode, cursor hidden; --width and --height "
        "then only size the window used if the monitor is disconnected",
    )


def _add_window_arguments(parser: argparse.ArgumentParser, hot_reload: bool) -> None:
    parser.add_argument("--width", type=int, default=800)
    parser.add_argument("--height", type=int, default=600)
    add_render_size_arguments(parser)
    parser.add_argument("--fps", type=int, default=60)
    add_monitor_arguments(parser)
    state = "on" if hot_reload else "off"
    for name, what in (("shaders", "GLSL shaders"), ("python", "the patch and the modules it imports")):
        parser.add_argument(
            f"--hot-reload-{name}",
            action=argparse.BooleanOptionalAction,
            default=hot_reload,
            help=f"Reload {what} when files change (default: {state})",
        )
    parser.add_argument(
        "--set", action=KeyValue, default=argparse.SUPPRESS, metavar="KEY=VALUE", help=SHARED_DOCS["set"]
    )
    parser.add_argument("--params", default=argparse.SUPPRESS, help=SHARED_DOCS["params"])
    parser.add_argument("--preset", metavar="NAME", default=argparse.SUPPRESS, help=SHARED_DOCS["preset"])
    parser.add_argument(
        "--no-vsync",
        dest="vsync",
        action="store_false",
        help="Do not wait for the display's refresh; pace frames to --fps by a timer",
    )
    parser.add_argument(
        "--no-control",
        dest="control",
        action="store_false",
        help="Do not open the local control socket that 'oblique ctl' connects to",
    )
    parser.add_argument(
        "--path", dest="light_path", action="store_true", help="Open the light path page of the show in the browser"
    )
    parser.add_argument(
        "--with-agent",
        action="store_true",
        help="Build together: let the agent of an 'oblique mcp' server change this show",
    )
    parser.add_argument(
        "--midi",
        default="all",
        metavar="NAME|all|none",
        help="MIDI inputs to listen to: those whose name contains NAME, all of them, or none (default: all)",
    )
    parser.add_argument(
        "--audio-required",
        action="store_true",
        help="Stop if a sound device of the patch is missing at the start. Without this the show "
        "starts silent and keeps looking for it",
    )
    parser.add_argument(
        "--av-offset-ms",
        type=_milliseconds,
        metavar="N",
        help="Make the picture react to the sound N ms earlier (negative: later). Default: what "
        "'oblique calibrate' stored for the sound output, else 0. Not stored. A live input can only "
        "be delayed: a positive N has no effect, as sound not yet captured cannot be analysed",
    )
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--log-file", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Print the resolved configuration and stop")
    parser.set_defaults(func=run_window)


def _milliseconds(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"not a finite number: {text}")
    return value


def run_calibrate(args: argparse.Namespace) -> None:
    """Run ``calibrate``."""
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        result = launch.calibrate(args.monitor, args.log_level)
    if args.json:
        print(json.dumps({"ok": True, "result": result.to_dict(), "warnings": []}, indent=2))
    else:
        print(result.summary())


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    except ObliqueError as err:
        return int(report_error(err, argparse.Namespace(json=True, debug=False)))
    try:
        status = args.func(args)
    except Exception as exc:
        return int(report_error(exc, args))
    return int(status or ExitCode.OK)


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
