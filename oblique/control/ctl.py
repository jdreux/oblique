"""What ``oblique ctl`` does."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from oblique.control.client import ControlClient
from oblique.control.protocol import METHODS
from oblique.control.sessions import Session, live_sessions
from oblique.core.errors import ObliqueError
from oblique.toolkit.listing import table
from oblique.toolkit.results import Result


@dataclass
class SessionList(Result):
    sessions: list[Session]

    def summary(self) -> str:
        if not self.sessions:
            return "No show is running."
        rows = [
            (str(session.pid), f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(session.started))}", session.patch)
            for session in self.sessions
        ]
        return table(("PID", "Started", "Patch"), rows, right=(0,))


@dataclass
class Answer(Result):
    """What a method returned, as it is."""

    value: Any

    def to_dict(self) -> Any:  # type: ignore[override]
        return self.value

    def summary(self) -> str:
        return "ok" if self.value == {} else json.dumps(self.value, indent=2)


@dataclass
class EventLine(Result):
    event: str
    data: dict[str, Any]

    def summary(self) -> str:
        return f"{self.event} {json.dumps(self.data)}"


def list_sessions() -> SessionList:
    """The running shows, the latest first."""
    return SessionList(live_sessions())


def call(method: str | None, arguments: list[str], session: str, role: str = "artist") -> Answer:
    """Call *method* of a running show with ``key=value`` *arguments*, as the *role* of the caller."""
    if method is None:
        raise ObliqueError("USAGE_ERROR", "No method was given.", f"The methods are {', '.join(METHODS)}.")
    params = read_arguments(arguments)
    if method == "frame.grab" and isinstance(params.get("path"), str):
        params["path"] = os.path.abspath(Path(params["path"]).expanduser())  # from here, not from where the show runs
    with ControlClient.connect(session, role=role) as client:
        return Answer(client.call(method, **params))


def follow(arguments: list[str], session: str) -> Iterator[EventLine]:
    """Subscribe, ``events`` being names with commas between, and give the events until interrupted."""
    params = read_arguments(arguments)
    if isinstance(params.get("events"), str):
        params["events"] = params["events"].split(",")
    with ControlClient.connect(session) as client:
        client.call("subscribe", **params)
        try:
            for name, data in client.events():
                yield EventLine(name, data)
        except KeyboardInterrupt:
            pass


def read_arguments(arguments: list[str]) -> dict[str, Any]:
    """``key=value`` pairs as a dict. A value that is valid JSON is read as such, any other is text."""
    params: dict[str, Any] = {}
    for argument in arguments:
        key, equals, text = argument.partition("=")
        if not key or not equals:
            raise ObliqueError("USAGE_ERROR", f"Expected key=value, got '{argument}'.", "See 'oblique ctl --help'.")
        try:
            params[key] = json.loads(text)
        except ValueError:
            params[key] = text
    return params
