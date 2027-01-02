"""The messages of the control socket: one JSON object per line, UTF-8, at most 1 MB per line."""

from __future__ import annotations

import json
from typing import Any, NoReturn

from oblique.core.errors import ObliqueError

PROTOCOL_VERSION = 1
MAX_LINE = 1_000_000  # bytes, with the newline

# Every method of the protocol. One that no feature has registered answers METHOD_NOT_AVAILABLE.
METHODS = (
    "hello",
    "subscribe",
    "params.list",
    "params.set",
    "params.reset",
    "params.widen",
    "reload",
    "frame.grab",
    "stats.get",
    "quit",
    "midi.list",
    "midi.inputs",
    "midi.learn",
    "midi.cancel",
    "midi.unmap",
    "preset.list",
    "preset.save",
    "preset.load",
    "scene.list",
    "scene.go",
    "blackout",
    "freeze",
    "panic",
    "note.mark",
    "note.add",
    "journal.list",
    "take.list",
    "take.save",
    "take.go",
    "options.offer",
    "options.show",
    "options.keep",
    "options.drop",
    "pause",
    "seek",
    "loop.set",
    "loop.clear",
    "machine.list",
    "machine.use",
    "path.get",
    "path.choose",
    "path.scale",
    "path.open",
    "edit.choices",
    "edit.swap",
    "edit.drop",
    "edit.undo",
    "edit.redo",
    "edit.discard",
    "edit.resume",
    "edit.keep",
    "edit.hand",
    "edit.save_state",
    "edit.reload_state",
)

# What a connection may do. It starts as "watch", and hello with a key of the show makes it another.
ROLES = ("watch", "agent", "artist")

_WATCH = frozenset(
    {"hello", "subscribe", "params.list", "stats.get", "frame.grab", "path.get", "journal.list"}
    | {"machine.list", "midi.list", "preset.list", "scene.list", "take.list"}
)
_AGENT = _WATCH | {
    "params.set",
    "params.reset",
    "reload",
    "scene.go",
    "preset.load",
    "take.save",
    "take.go",
    "options.offer",
    "loop.set",
    "loop.clear",
}


def may_call(role: str, method: str) -> bool:
    """Whether a connection with *role* may call *method*. One that is not listed is the artist's."""
    return role == "artist" or method in (_AGENT if role == "agent" else _WATCH)


# Every event that a server may publish.
EVENTS = (
    "telemetry",
    "param_changed",
    "params_list_changed",
    "status",
    "error",
    "log",
    "journal",
    "path.changed",
    "path.frame",
)

# Dropped first when a client does not keep up: the next one replaces them.
EXPENDABLE_EVENTS = frozenset({"telemetry"})

# Only the newest waits for a client: an older one that has not gone out is dropped.
LATEST_EVENTS = frozenset({"path.frame"})


def encode(message: dict[str, Any]) -> bytes:
    """*message* as one line. Raises :class:`ValueError` if it is too long or holds NaN or infinity."""
    line = json.dumps(message, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    if len(line) > MAX_LINE:
        raise ValueError(f"The message is {len(line)} bytes long; the limit is {MAX_LINE}.")
    return line


def decode(line: bytes) -> dict[str, Any]:
    """The object on *line*. Raises :class:`~oblique.core.errors.ObliqueError` with ``BAD_REQUEST``."""
    try:
        message = json.loads(line, parse_constant=_refuse_constant)
    except (ValueError, RecursionError) as exc:
        raise bad_request(f"The line is not JSON: {exc}") from exc
    if not isinstance(message, dict):
        raise bad_request("The line does not hold a JSON object.")
    return message


def bad_request(message: str) -> ObliqueError:
    return ObliqueError(
        "BAD_REQUEST", message, 'Send one object per line, such as {"id": 1, "method": "hello", "params": {}}.'
    )


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not a JSON number")
