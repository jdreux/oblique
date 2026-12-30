"""The running shows of this user, as files in ``~/.oblique/run/`` (``$OBLIQUE_RUN_DIR`` replaces the folder).

A show with process id ``<pid>`` has these files there. ``<pid>.sock`` is its control socket.
``<pid>.artist`` holds the key that lets a connection do everything, and ``<pid>.agent``, only with
``--with-agent``, the key for what an agent may do. ``<pid>.json`` describes the show::

    {"pid": 4711, "patch": "projects.umbra.patch", "started": 1798531200.5, "socket": "/…/4711.sock", "protocol": 1,
     "agent": false}

``started`` is in seconds since 1970. The description is written once the socket accepts connections.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from oblique.core.errors import ObliqueError

_CONNECT_SECONDS = 1.0
_KEYED_ROLES = ("artist", "agent")
_SUFFIXES = {".sock", ".json", ".partial", *(f".{role}" for role in _KEYED_ROLES)}


@dataclass(frozen=True)
class Session:
    """One running show."""

    pid: int
    patch: str
    started: float  # seconds since 1970
    socket: str
    protocol: int
    agent: bool = False  # the artist lets an agent change it


def run_dir() -> Path:
    override = os.environ.get("OBLIQUE_RUN_DIR")
    return Path(override).expanduser() if override else Path.home() / ".oblique" / "run"


def make_run_dir() -> Path:
    """The folder, made if missing, that only this user may enter."""
    folder = run_dir()
    existed = folder.exists()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not (existed and os.environ.get("OBLIQUE_RUN_DIR")):  # a folder of the user's choice stays as it is
        folder.chmod(0o700)
    return folder


def session_files(pid: int) -> tuple[Path, Path]:
    """The socket and the description of the show with process id *pid*."""
    folder = run_dir()
    return folder / f"{pid}.sock", folder / f"{pid}.json"


def _key_file(pid: int, role: str) -> Path:
    return run_dir() / f"{pid}.{role}"


def write_keys(pid: int, agent: bool) -> dict[str, str]:
    """Make the keys of the show *pid*, each in a file that only this user may read. Returns them by role."""
    keys = {role: secrets.token_hex(32) for role in _KEYED_ROLES if role != "agent" or agent}
    for role, key in keys.items():
        with open(os.open(_key_file(pid, role), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(key)
    return keys


def read_key(pid: int, role: str) -> str:
    """The key that gives a connection to the show *pid* the *role*, ``artist`` or ``agent``.

    Raises :class:`~oblique.core.errors.ObliqueError` with ``LIVE_CONTROL_DISABLED``.
    """
    try:
        return _key_file(pid, role).read_text()
    except FileNotFoundError:
        if role == "agent":
            message = f"The show {pid} is not open to an agent."
            hint = "The artist opens a show to an agent with 'oblique live <patch> --with-agent'."
        else:
            message, hint = f"The show {pid} has no key for its artist.", "Start it again with this version of Oblique."
        raise ObliqueError("LIVE_CONTROL_DISABLED", message, hint) from None
    except OSError as exc:
        message = f"The key of the show {pid} cannot be read: {exc.strerror}."
        raise ObliqueError("LIVE_CONTROL_DISABLED", message, "Only the user who started the show can.") from exc


def write_session(session: Session) -> None:
    description = session_files(session.pid)[1]
    partial = description.with_suffix(".partial")
    partial.write_text(json.dumps(asdict(session)) + "\n", encoding="utf-8")
    partial.replace(description)


def remove_session(pid: int) -> None:
    for path in (*session_files(pid), *(_key_file(pid, role) for role in _KEYED_ROLES)):
        path.unlink(missing_ok=True)


def remove_stale() -> None:
    """Remove the files of shows whose process is gone."""
    for path in _files():
        if path.stem.isdecimal() and not _is_running(int(path.stem)):
            path.unlink(missing_ok=True)


def live_sessions() -> list[Session]:
    """The shows that accept connections, the latest first. Files of processes that are gone are removed."""
    remove_stale()
    found = [session for path in _files() if path.suffix == ".json" and (session := _read(path)) and _answers(session)]
    return sorted(found, key=lambda session: session.started, reverse=True)


def find_session(wanted: int | str | None = None) -> Session:
    """The show with process id *wanted*, or the one started last for ``None`` or ``latest``.

    Raises :class:`~oblique.core.errors.ObliqueError` with ``SESSION_NOT_FOUND``.
    """
    running = live_sessions()
    if wanted in (None, "latest"):
        if running:
            return running[0]
        message = "No show is running."
    else:
        for session in running:
            if str(session.pid) == str(wanted):
                return session
        message = f"No running show has the process id '{wanted}'."
    listed = ", ".join(f"{session.pid} ({session.patch})" for session in running)
    hint = f"Running: {listed}." if running else "Start one with 'oblique start <patch>' or 'oblique live <patch>'."
    raise ObliqueError("SESSION_NOT_FOUND", message, hint, details={"sessions": [s.pid for s in running]})


def wait_for_session(process: subprocess.Popen, timeout: float = 30.0) -> Session:
    """The show that *process*, an ``oblique start`` run directly by this Python, opens. It opens with the window.

    Raises :class:`~oblique.core.errors.ObliqueError` with ``SESSION_NOT_FOUND`` if the process ends
    first, or after *timeout* seconds.
    """
    deadline = time.monotonic() + timeout
    while True:
        session = _read(session_files(process.pid)[1])
        if session is not None and _answers(session):
            return session
        if process.poll() is not None:
            message = f"The process {process.pid} ended with status {process.returncode} before its show opened."
            raise ObliqueError("SESSION_NOT_FOUND", message, "See what it printed.")
        if time.monotonic() > deadline:
            message = f"The process {process.pid} opened no show within {timeout:g} s."
            raise ObliqueError("SESSION_NOT_FOUND", message, "It may still be loading its patch.")
        time.sleep(0.05)


def _files() -> list[Path]:
    try:
        return [path for path in run_dir().iterdir() if path.suffix in _SUFFIXES]
    except OSError:
        return []


def _read(path: Path) -> Session | None:
    try:
        return Session(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        pass
    return pid > 0


def _answers(session: Session) -> bool:
    """Whether the socket accepts connections. A process id is used again after its process is gone."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(_CONNECT_SECONDS)
        try:
            probe.connect(session.socket)
        except OSError:
            return False
    return True
