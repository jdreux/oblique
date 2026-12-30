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
    "reload",
    "frame.grab",
    "stats.get",
    "quit",
    "midi.list",
    "midi.learn",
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
    "seek",
    "loop.set",
    "loop.clear",
    "path.get",
    "path.choose",
    "path.scale",
    "path.open",
)

# Every event that a server may publish.
EVENTS = (
    "telemetry",
    "param_changed",
    "params_list_changed",
    "status",
    "error",
    "log",
    "chart",
    "journal",
    "path.changed",
    "path.frame",
)

# Dropped first when a client does not keep up: the next one replaces them.
EXPENDABLE_EVENTS = frozenset({"telemetry", "chart"})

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
