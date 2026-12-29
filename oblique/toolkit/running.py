"""Tools for a running show, over its control socket (docs/control-protocol.md).

``oblique ctl`` covers the shell, so none of them has a command. Each takes the handle of a show,
its process id as text, as ``live_sessions`` and ``live_start`` return it. There is no current show
and no ``latest``.

The tools that change a show are off until :func:`allow_control` turns them on, which
``oblique mcp --allow-live-control`` does. Blackout, panic and quit have no tool.
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import output_file, output_folder

if TYPE_CHECKING:
    from oblique.control.client import ControlClient

_START_SECONDS = 60.0  # for a patch to load and its window to open
_RELOAD_SECONDS = 60.0
_STOP_SECONDS = 10.0
_LOG_LINES = 8  # of a show that did not start, in the error
_REPORTED = re.compile(r"^error\[([A-Z_]+)\]: (.*)$", re.MULTILINE)  # how a command reports a failure

_control_allowed = False
_started: dict[str, subprocess.Popen] = {}  # the shows started here, by handle


def allow_control(allowed: bool) -> None:
    """Whether the tools that change a show work in this process. They do not at first."""
    global _control_allowed
    _control_allowed = allowed


def _require_control() -> None:
    if not _control_allowed:
        raise ObliqueError(
            "LIVE_CONTROL_DISABLED",
            "This server may watch running shows, not change them.",
            "If the performer agrees, start it with 'oblique mcp --allow-live-control'.",
        )


def _connect(session: str) -> ControlClient:
    from oblique.control.client import ControlClient

    _reap()
    if not session.isdecimal():
        message = f"'{session}' is not the handle of a show."
        raise ObliqueError("SESSION_NOT_FOUND", message, "live_sessions lists the handles.")
    return ControlClient.connect(int(session))


def _reap() -> None:
    """Collect the exit status of shows started here that have ended, so that their ids are free."""
    for process in _started.values():
        process.poll()


def _call(session: str, method: str, /, **params: Any) -> Any:
    with _connect(session) as show:
        return show.call(method, **{name: value for name, value in params.items() if value is not None})


@dataclass
class LiveSessions(Result):
    sessions: list[dict[str, Any]]  # session, patch, started and started_by_this_server

    def summary(self) -> str:
        if not self.sessions:
            return "No show is running."
        return "\n".join(f"session {entry['session']}: {entry['patch']}" for entry in self.sessions)


@dataclass
class LiveParams(Result):
    session: str
    params: list[dict[str, Any]]  # what params.list returns

    def summary(self) -> str:
        values = ", ".join(f"{entry['key']}={entry['value']:g}" for entry in self.params)
        return f"{len(self.params)} values: {values}"


@dataclass
class LiveFrame(Result):
    session: str
    path: ImagePath
    width: int
    height: int

    def summary(self) -> str:
        return f"Frame of session {self.session}, {self.width}x{self.height}: {self.path}"


@dataclass
class LiveStats(Result):
    session: str
    stats: dict[str, Any]  # what stats.get returns

    def summary(self) -> str:
        telemetry = self.stats["telemetry"]
        return (
            f"Frame {telemetry['frame']}, {telemetry['fps']:.1f} fps, {telemetry['dropped']} dropped, "
            f"audio {self.stats['audio']['state']}"
        )


@dataclass
class LiveCall(Result):
    session: str
    method: str
    result: Any  # what the method returned

    def summary(self) -> str:
        return f"{self.method} on session {self.session}: {self.result}"


@dataclass
class LiveReload(Result):
    session: str
    state: str  # ok, failed, or requested when the outcome is not known
    errors: list[dict[str, Any]]

    def summary(self) -> str:
        found = "; ".join(f"{error['code']}: {error['message']}" for error in self.errors)
        return f"Reload of session {self.session}: {self.state}" + (f". {found}" if found else "")


@dataclass
class LiveStarted(Result):
    session: str
    patch: str
    log: str  # the file with everything the show prints

    def summary(self) -> str:
        return f"Started session {self.session} with {self.patch}. Log: {self.log}"


@dataclass
class LiveStopped(Result):
    session: str
    exit_status: int
    forced: bool  # it did not quit when asked, and was ended

    def summary(self) -> str:
        how = "was ended by force" if self.forced else "quit"
        return f"Session {self.session} {how}, status {self.exit_status}."


@tool("live_sessions", "List the running shows.")
def live_sessions() -> LiveSessions:
    """List the shows of this user that are running, the one started last first."""
    from oblique.control import sessions

    _reap()
    return LiveSessions(
        [
            {
                "session": str(found.pid),
                "patch": found.patch,
                "started": found.started,
                "started_by_this_server": str(found.pid) in _started,
            }
            for found in sessions.live_sessions()
        ]
    )


@tool("live_get_params", "List the values of a running show.")
def live_get_params(*, session: str) -> LiveParams:
    """List the values that can be set, with their ranges.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    return LiveParams(session, _call(session, "params.list"))


@tool("live_grab_frame", "See the picture of a running show.")
def live_grab_frame(*, session: str, max_width: int | None = None, out_dir: str | None = None) -> LiveFrame:
    """Write the last good picture of the show as a PNG and return it.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        max_width: Shrink the picture to this width if it is wider.
    """
    path = output_file("live_grab_frame", out_dir, "frame.png")
    written = _call(session, "frame.grab", path=str(path), max_width=max_width)
    return LiveFrame(session, ImagePath(written["path"]), written["width"], written["height"])


@tool("live_stats", "Read the frame times and audio state of a running show.")
def live_stats(*, session: str) -> LiveStats:
    """Read frames per second, frame times, dropped frames, the profiler and the audio status.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    return LiveStats(session, _call(session, "stats.get"))


@tool("live_set_param", "Set a value of a running show. Needs --allow-live-control.")
def live_set_param(*, session: str, key: str, value: float, ramp_s: float = 0.0) -> LiveCall:
    """Set one value; the audience sees it from the next frame.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        key: Which value, as live_get_params lists it.
        value: The number to set. It is moved into the value's range.
        ramp_s: Seconds over which to move there, 0 for at once.
    """
    _require_control()
    return LiveCall(session, "params.set", _call(session, "params.set", key=key, value=value, ramp_s=ramp_s))


@tool("live_reload", "Make a running show load its files again. Needs --allow-live-control.")
def live_reload(*, session: str) -> LiveReload:
    """Load the patch and shaders of the show again and report whether that worked.

    After a failure the show keeps drawing the last good version.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    _require_control()
    with _connect(session) as show:
        show.timeout = _RELOAD_SECONDS
        show.call("subscribe", events=["status", "error"])
        list(show.events(timeout=0))  # the state from before
        show.call("reload")
        # The show reloads before it draws the next frame, so this answer comes after the outcome.
        show.call("stats.get")
        events = list(show.events(timeout=0))
    states = [event.data["reload"]["state"] for event in events if "reload" in event.data]
    errors = [event.data for event in events if event.name == "error"]
    state = "failed" if "failed" in states else "ok" if "ok" in states else "requested"
    return LiveReload(session, state, errors)


@tool("live_scene_go", "Change the scene of a running show. Needs --allow-live-control.")
def live_scene_go(*, session: str, name: str, fade_s: float | None = None) -> LiveCall:
    """Fade to another scene of the patch.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        name: Name of the scene.
        fade_s: Seconds the fade takes; the show's default when not given.
    """
    _require_control()
    return LiveCall(session, "scene.go", _call(session, "scene.go", name=name, fade_s=fade_s))


@tool("live_preset_load", "Load a preset in a running show. Needs --allow-live-control.")
def live_preset_load(*, session: str, name: str, morph_s: float | None = None) -> LiveCall:
    """Set the values that were saved as a preset.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        name: Name of the preset.
        morph_s: Seconds over which to move there; at once when not given.
    """
    _require_control()
    return LiveCall(session, "preset.load", _call(session, "preset.load", name=name, morph_s=morph_s))


@tool("live_start", "Start a show in its own window and process. Needs --allow-live-control.")
def live_start(*, patch: str, width: int = 800, height: int = 600, fps: int = 60) -> LiveStarted:
    """Run 'oblique start' on a patch and return the handle of its show.

    The show goes on when this server ends; live_stop ends it.

    Args:
        width: Width of the window.
        height: Height of the window.
        fps: Frames per second to aim for.
    """
    _require_control()
    from oblique.control.sessions import wait_for_session

    if patch == "repl" or patch.startswith("-"):
        raise ObliqueError("USAGE_ERROR", f"'{patch}' does not name a patch.")
    log = output_folder("live_start", None) / "show.log"
    command = [sys.executable, "-m", "oblique.cli", "start", patch]
    command += ["--width", str(width), "--height", str(height), "--fps", str(fps)]
    with log.open("wb") as output:
        # Its own process group: an interrupt meant for the client of this server does not end the show.
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=True
        )
    try:
        found = wait_for_session(process, _START_SECONDS)
    except BaseException as exc:
        _end(process)
        if not isinstance(exc, ObliqueError):
            raise
        raise _start_failure(log, exc) from exc
    _started[str(found.pid)] = process
    return LiveStarted(str(found.pid), patch, str(log))


def _start_failure(log: Path, exc: ObliqueError) -> ObliqueError:
    """What the show itself reported, or else *exc* with the end of what it printed."""
    text = log.read_text(encoding="utf-8", errors="replace")
    reported = _REPORTED.findall(text)
    code, message = reported[-1] if reported else ("LIVE_START_FAILED", exc.message)
    tail = " | ".join(text.strip().splitlines()[-_LOG_LINES:])
    return ObliqueError(code, message, f"The show's log is {log}. It ends: {tail}", details={"log": str(log)})


def _end(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@tool("live_stop", "Stop a show that live_start of this server started. Needs --allow-live-control.")
def live_stop(*, session: str) -> LiveStopped:
    """End a show that this server started. Shows started by anyone else are left alone.

    Args:
        session: Handle of the show, from live_start.
    """
    _require_control()
    process = _started.get(session)
    if process is None:
        with _connect(session):  # SESSION_NOT_FOUND for a handle of no show
            pass
        raise ObliqueError(
            "SESSION_NOT_OWNED",
            f"This server did not start the show {session}.",
            "Only the person who started it stops it.",
        )
    if process.poll() is not None:
        del _started[session]
        message = f"The show {session} has already ended, with status {process.returncode}."
        raise ObliqueError("SESSION_NOT_FOUND", message, "live_sessions lists the running shows.")
    forced = False
    try:
        _call(session, "quit")
        process.wait(_STOP_SECONDS)
    except (ObliqueError, subprocess.TimeoutExpired):
        forced = process.poll() is None
        _end(process)
    del _started[session]
    return LiveStopped(session, process.returncode, forced)
