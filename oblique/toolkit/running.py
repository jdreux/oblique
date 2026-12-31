"""Tools for a running show, over its control socket (docs/control-protocol.md).

``oblique ctl`` covers the shell, so none of them has a command. Each takes the handle of a show,
its process id as text, as ``live_sessions`` and ``live_start`` return it. There is no current show
and no ``latest``.

The tools that change a show work on one that the artist opened to an agent, with
``oblique live <patch> --with-agent``. For every other show they are off until :func:`allow_control`
turns them on, which ``oblique mcp --allow-live-control`` does. The show itself refuses what the
connection's role does not allow. Blackout, panic and quit have no tool.
"""

from __future__ import annotations

import re
import secrets
import subprocess
import sys
import tempfile
import time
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
_LONGEST_WAIT = 300.0  # for the artist
_LISTENING_SECONDS = 1.0  # at a stretch, as a call can only be ended in between
_NOTE_PICTURES = 4  # sent with one answer
_WATCH_COLUMNS = 4
_LOG_LINES = 8  # of a show that did not start, in the error
_REPORTED = re.compile(r"^error\[([A-Z_]+)\]: (.*)$", re.MULTILINE)  # how a command reports a failure

_control_allowed = False
_started: dict[str, subprocess.Popen] = {}  # the shows started here, by handle


def allow_control(allowed: bool) -> None:
    """Whether the tools that change a show work here on every show. They do not at first."""
    global _control_allowed
    _control_allowed = allowed


def _role(session: str | None) -> str:
    """What this server may be to the show *session*."""
    from oblique.control import sessions

    if _control_allowed:
        return "artist"
    opened = any(str(found.pid) == session and found.agent for found in sessions.live_sessions())
    return "agent" if opened else "watch"


def _require_control(session: str | None = None) -> None:
    """Raise unless the artist lets an agent change the show *session*, or every show."""
    if _role(session) != "watch":
        return
    raise ObliqueError(
        "LIVE_CONTROL_DISABLED",
        "This show may be watched, not changed.",
        "The artist opens a show to an agent with 'oblique live <patch> --with-agent'. Ask them to; do not "
        "start one in their place.",
    )


def _connect(session: str) -> ControlClient:
    from oblique.control.client import ControlClient

    _reap()
    if not session.isdecimal():
        message = f"'{session}' is not the handle of a show."
        raise ObliqueError("SESSION_NOT_FOUND", message, "live_sessions lists the handles.")
    return ControlClient.connect(int(session), role=_role(session))


def _reap() -> None:
    """Collect the exit status of shows started here that have ended, so that their ids are free."""
    for process in _started.values():
        process.poll()


def _call(session: str, method: str, /, **params: Any) -> Any:
    with _connect(session) as show:
        return show.call(method, **{name: value for name, value in params.items() if value is not None})


@dataclass
class LiveSessions(Result):
    sessions: list[dict[str, Any]]  # session, patch, started, with_agent and started_by_this_server

    def summary(self) -> str:
        if not self.sessions:
            return "No show is running."
        return "\n".join(
            f"session {entry['session']}: {entry['patch']}" + (" (open to an agent)" if entry["with_agent"] else "")
            for entry in self.sessions
        )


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
    # Values that were set and so hide what the file says now: key, file and set. live_reset_params ends that
    hidden: list[dict[str, Any]]

    def summary(self) -> str:
        hidden = ", ".join(f"{entry['key']} is {entry['set']:g}, not {entry['file']:g}" for entry in self.hidden)
        hidden = f". Set by hand, so the file does not show: {hidden}" if hidden else ""
        found = "; ".join(f"{error['code']}: {error['message']}" for error in self.errors)
        return f"Reload of session {self.session}: {self.state}" + (f". {found}" if found else "") + hidden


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


@dataclass
class LiveFeedback(Result):
    session: str
    entries: list[dict[str, Any]]  # of the journal, the oldest first; a note has its picture
    last: int  # pass it as since the next time
    t: float  # where in the track the show is
    # Values that differ from the files: key, value, file (the patch's own) and multiplies
    values: list[dict[str, Any]]
    state: dict[str, Any]  # take, options, loop, scene, reload and error
    pictures: list[ImagePath]  # of the last few notes

    def summary(self) -> str:
        from oblique.core.sketchbook import spoken

        said = [
            f"{entry['by']}, {entry['kind']} at {entry.get('t', 0):.1f} s: {spoken(entry)}" for entry in self.entries
        ]
        values = ", ".join(
            f"{entry['key']} {'x' if entry['multiplies'] else ''}{entry['value']:g} (file {entry['file']:g})"
            for entry in self.values
        )
        return "\n".join([*(said or ["Nothing new was said."]), f"Set over the files: {values or 'nothing'}"])


@dataclass
class LiveWatch(Result):
    session: str
    path: ImagePath
    times: list[float]

    def summary(self) -> str:
        return f"{len(self.times)} frames of session {self.session}, {self.times[0]:.1f} to {self.times[-1]:.1f} s"


def _set_by_hand(params: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in params if entry["set"] and entry["key"] != "master.level"]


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
                "with_agent": found.agent,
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
    new = path.with_name(f".grab-{secrets.token_hex(4)}.png")  # a show replaces no file for an agent
    try:
        written = _call(session, "frame.grab", path=str(new), max_width=max_width)
        new.replace(path)
    finally:
        new.unlink(missing_ok=True)
    return LiveFrame(session, ImagePath(path), written["width"], written["height"])


@tool("live_stats", "Read the frame times and audio state of a running show.")
def live_stats(*, session: str) -> LiveStats:
    """Read frames per second, frame times, dropped frames, the profiler and the audio status.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    return LiveStats(session, _call(session, "stats.get"))


@dataclass
class LiveMachines(Result):
    session: str
    machines: list[dict[str, Any]]  # machine, label, device, state and channels, as in ``machine.list``

    def summary(self) -> str:
        lines = []
        for machine in self.machines:
            lines.append(f"{machine['label'] or 'Elektron machine'}: {machine['state']}")
            for channel in machine["channels"]:
                own = f" ({', '.join(channel['names'])})" if channel["names"] else ""
                lines.append(f"  {channel['name']}{own}: level {channel['level']}")
        return "\n".join(lines) or "The patch listens to no Elektron machine."


@tool("live_machines", "List the Elektron channels that a running show hears.")
def live_machines(*, session: str) -> LiveMachines:
    """List each Elektron machine of the patch: its named channels with their loudness now, and whether it is there.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    return LiveMachines(session, _call(session, "machine.list"))


@tool("live_set_param", "Set a value of a running show. Needs the artist's leave.")
def live_set_param(*, session: str, key: str, value: float, ramp_s: float = 0.0) -> LiveCall:
    """Set one value; the audience sees it from the next frame.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        key: Which value, as live_get_params lists it.
        value: The number to set. It is moved into the value's range.
        ramp_s: Seconds over which to move there, 0 for at once.
    """
    _require_control(session)
    return LiveCall(session, "params.set", _call(session, "params.set", key=key, value=value, ramp_s=ramp_s))


@tool("live_reload", "Make a running show load its files again. Needs the artist's leave.")
def live_reload(*, session: str) -> LiveReload:
    """Load the patch and shaders of the show again and report whether that worked.

    After a failure the show keeps drawing the last good version.

    Args:
        session: Handle of the show, from live_sessions or live_start.
    """
    _require_control(session)
    with _connect(session) as show:
        show.timeout = _RELOAD_SECONDS
        show.call("subscribe", events=["status", "error"])
        list(show.events(timeout=0))  # the state from before
        show.call("reload")
        # The show reloads before it draws the next frame, so this answer comes after the outcome.
        show.call("stats.get")
        events = list(show.events(timeout=0))
        params = show.call("params.list")
    states = [event.data["reload"]["state"] for event in events if "reload" in event.data]
    errors = [event.data for event in events if event.name == "error"]
    state = "failed" if "failed" in states else "ok" if "ok" in states else "requested"
    hidden = [
        {"key": entry["key"], "file": entry["default"], "set": entry["value"]}
        for entry in _set_by_hand(params)
        if not entry["bound"] and entry["value"] != entry["default"]
    ]
    return LiveReload(session, state, errors, hidden)


@tool("live_scene_go", "Change the scene of a running show. Needs the artist's leave.")
def live_scene_go(*, session: str, name: str, fade_s: float | None = None) -> LiveCall:
    """Fade to another scene of the patch.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        name: Name of the scene.
        fade_s: Seconds the fade takes; the show's default when not given.
    """
    _require_control(session)
    return LiveCall(session, "scene.go", _call(session, "scene.go", name=name, fade_s=fade_s))


@tool("live_preset_load", "Load a preset in a running show. Needs the artist's leave.")
def live_preset_load(*, session: str, name: str, morph_s: float | None = None) -> LiveCall:
    """Set the values that were saved as a preset.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        name: Name of the preset.
        morph_s: Seconds over which to move there; at once when not given.
    """
    _require_control(session)
    return LiveCall(session, "preset.load", _call(session, "preset.load", name=name, morph_s=morph_s))


@tool("live_start", "Start a show in its own window and process. Needs --allow-live-control.")
def live_start(*, patch: str, width: int = 800, height: int = 600, fps: int = 60) -> LiveStarted:
    """Run 'oblique live' on a patch and return the handle of its show.

    The show goes on when this server ends; live_stop ends it.

    Args:
        width: Width of the window.
        height: Height of the window.
        fps: Frames per second to aim for.
    """
    _require_control()
    from oblique.control.sessions import wait_for_session

    if patch.startswith("-"):
        raise ObliqueError("USAGE_ERROR", f"'{patch}' does not name a patch.")
    log = output_folder("live_start", None) / "show.log"
    command = [sys.executable, "-m", "oblique.cli", "live", patch]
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


@tool("live_stop", "Stop a show that live_start of this server started. Needs the artist's leave.")
def live_stop(*, session: str) -> LiveStopped:
    """End a show that this server started. Shows started by anyone else are left alone.

    Args:
        session: Handle of the show, from live_start.
    """
    _require_control(session)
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


# -- Building together ------------------------------------------------------


@tool("live_feedback", "Read what the artist said, chose and set in a running show, and wait for it.")
def live_feedback(*, session: str, since: int = 0, wait_s: float = 0.0) -> LiveFeedback:
    """Read the patch's journal after an entry, and the values that differ from its files.

    The artist writes into it with the control methods note.add, options.keep, options.drop and
    take.save. Their notes come with a picture of the moment. Values they
    moved are in no file until you write them there; then call live_reset_params.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        since: Only entries after the one with this id: last of the call before.
        wait_s: Seconds to wait for the artist when there is nothing new from them, at most 300. Stay
            under your client's own limit for a call.
    """
    with _connect(session) as show:
        show.call("subscribe", events=["status", "journal"])  # first, so that nothing falls in between
        entries = show.call("journal.list", since=since)
        deadline = time.monotonic() + min(max(wait_s, 0.0), _LONGEST_WAIT)
        state: dict[str, Any] = {}
        while True:
            heard = any(entry["by"] == "artist" for entry in entries)
            left = 0.0 if heard else max(0.0, deadline - time.monotonic())
            event = next(show.events(timeout=min(left, _LISTENING_SECONDS)), None)
            if event is None:
                if left > 0.0 and show.closed:
                    raise ObliqueError("SESSION_LOST", f"The show {session} has ended.")
                if left > _LISTENING_SECONDS:
                    continue
                break
            if event.name == "status":
                state |= event.data
            else:
                entries = show.call("journal.list", since=since)  # with the picture, by now or soon
        entries = show.call("journal.list", since=since)
        params = show.call("params.list")
        telemetry = show.call("stats.get")["telemetry"]
    values = [
        {"key": entry["key"], "value": entry["value"], "file": entry["default"], "multiplies": entry["bound"]}
        for entry in _set_by_hand(params)
    ]
    pictures = [ImagePath(entry["picture"]) for entry in entries if entry["kind"] == "note" and "picture" in entry]
    return LiveFeedback(
        session,
        entries,
        entries[-1]["id"] if entries else since,
        telemetry["t"],
        values,
        {name: state.get(name) for name in ("take", "options", "loop", "scene", "reload", "error")},
        pictures[-_NOTE_PICTURES:],
    )


@tool("live_watch", "See a few seconds of a running show as a strip of frames.")
def live_watch(*, session: str, seconds: float = 4.0, frames: int = 8, out_dir: str | None = None) -> LiveWatch:
    """Grab frames evenly over the next seconds, as the artist sees them, with the time on each.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        seconds: How long to watch, at most 30.
        frames: How many frames, from 2 to 16.
    """
    if not 0 < seconds <= 30 or not 2 <= frames <= 16:
        raise ObliqueError("USAGE_ERROR", "seconds must be above 0 and at most 30, and frames from 2 to 16.")
    import numpy as np
    from PIL import Image

    from oblique.core import contact_sheet as sheet

    path = output_file("live_watch", out_dir, "watch.png")
    pictures, times = [], []
    with _connect(session) as show, tempfile.TemporaryDirectory(prefix="oblique-watch-") as folder:
        began = time.monotonic()
        for i in range(frames):
            time.sleep(max(0.0, began + i * seconds / (frames - 1) - time.monotonic()))
            grabbed = show.call("frame.grab", path=f"{folder}/{i}.png", max_width=640)
            with Image.open(grabbed["path"]) as picture:
                pictures.append(np.asarray(picture.convert("RGB"), dtype=np.float32) / 255.0)
            times.append(grabbed["t"])
    height, width = pictures[0].shape[:2]
    rows = -(-frames // _WATCH_COLUMNS)
    size = sheet.fit_cell(_WATCH_COLUMNS, rows, 384, width / height)
    strips = []
    for first in range(0, frames, _WATCH_COLUMNS):
        cells = slice(first, first + _WATCH_COLUMNS)
        labels = [sheet.time_label(t, 2) for t in times[cells]]
        strips.append(sheet.draw_row(pictures[cells], labels, size, _WATCH_COLUMNS))
    sheet.stack(strips).save(path)
    return LiveWatch(session, ImagePath(path), times)


@tool("live_offer", "Put options up for the artist to flip through while the music plays. Needs the artist's leave.")
def live_offer(*, session: str, options: list[str], question: str = "") -> LiveCall:
    """Offer sets of values. The picture stays as it is until the artist shows one.

    The control method options.show step=1 goes to the next one, by way of how it was, options.keep keeps
    the one on screen and options.drop turns all of them down. live_feedback tells which. For options that
    need other code, keep each as a take (live_take_save) and let the artist step through them with
    take.go step=1 or step=-1.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        options: 1 to 9, each "name: key=value, key=value" with keys from live_get_params.
        question: What the choice is about, shown beside the names.
    """
    from oblique.toolkit.sketchbook import parse_option

    _require_control(session)
    offered = []
    for option in options:
        name, patch, values = parse_option(option, "")
        if patch:
            raise ObliqueError("USAGE_ERROR", f"'{name}' has no values.", 'Write "name: key=value, key=value".')
        offered.append({"name": name, "values": values})
    result = _call(session, "options.offer", options=offered, question=question)
    return LiveCall(session, "options.offer", result)


@tool("live_reset_params", "Let the patch's files decide values again. Needs the artist's leave.")
def live_reset_params(*, session: str, keys: list[str]) -> LiveCall:
    """Take back what was set for these keys. Do this once you have written the values into the patch.

    Until then a value that was set hides every later edit of it in the file.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        keys: The keys, as live_feedback or live_get_params lists them.
    """
    _require_control(session)
    return LiveCall(session, "params.reset", _call(session, "params.reset", keys=keys))


@tool(
    "live_take_save",
    "Keep what a running show draws as a take: files, set values and picture. Needs the artist's leave.",
)
def live_take_save(*, session: str, note: str = "") -> LiveCall:
    """Keep a version to go back to. The show does not change.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        note: What this take is, in a few words the artist will recognise.
    """
    _require_control(session)
    return LiveCall(session, "take.save", _call(session, "take.save", note=note, by="agent"))


@tool("live_take_go", "Go to a take in a running show, files and values. Needs the artist's leave.")
def live_take_go(*, session: str, number: int) -> LiveCall:
    """Put a take's files and values back. What was there is kept as a take first, unless it is in one.

    This writes the patch's files: read them again before you edit them.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        number: Which take, as sketchbook lists them.
    """
    _require_control(session)
    return LiveCall(session, "take.go", _call(session, "take.go", number=number, by="agent"))


@tool("live_loop", "Go round a passage of the track in a running show, or stop that. Needs the artist's leave.")
def live_loop(*, session: str, start: float | None = None, end: float | None = None) -> LiveCall:
    """Repeat the passage you are working on, so that nobody waits for the drop. Without times, stop.

    Args:
        session: Handle of the show, from live_sessions or live_start.
        start: Where the passage starts, in seconds of the track.
        end: Where it ends.
    """
    _require_control(session)
    if (start is None) != (end is None):
        raise ObliqueError("USAGE_ERROR", "Give both start and end, or neither to stop.")
    method = "loop.clear" if start is None else "loop.set"
    return LiveCall(session, method, _call(session, method, start=start, end=end))
