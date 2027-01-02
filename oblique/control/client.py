"""The other end of the control socket, for the light path page, ``oblique ctl``, the MCP server and scripts."""

from __future__ import annotations

import itertools
import socket
import threading
from collections import deque
from collections.abc import Iterator
from typing import Any, NamedTuple

from oblique.control.protocol import MAX_LINE, ROLES, decode, encode
from oblique.control.sessions import Session, find_session, read_key
from oblique.core.errors import ObliqueError

_KEPT_EVENTS = 4096  # events not yet read; older ones are dropped


class Event(NamedTuple):
    name: str
    data: dict[str, Any]


class ControlClient:
    """
    A connection to a running show::

        with ControlClient.connect(role="artist") as show:
            show.call("params.set", key="umbra.intensity", value=0.8)
            show.call("subscribe", events=["telemetry"])
            for event in show.events():
                print(event.name, event.data)

    A thread reads the socket, so one thread may wait for events while others make calls.
    """

    def __init__(self, connection: socket.socket, session: Session, timeout: float = 10.0) -> None:
        self.session = session
        self.timeout = timeout  # seconds a call waits for its answer
        self._socket = connection
        self._sending = threading.Lock()
        self._ids = itertools.count(1)
        self._changed = threading.Condition()  # guards the three below
        self._answers: dict[int, dict[str, Any] | None] = {}  # None while waiting
        self._events: deque[Event] = deque(maxlen=_KEPT_EVENTS)
        self._closed = False
        self._reader = threading.Thread(target=self._read, name="control-client", daemon=True)
        self._reader.start()

    @classmethod
    def connect(cls, session: int | str | None = None, timeout: float = 10.0, role: str = "watch") -> ControlClient:
        """Connect to the show with process id *session*, or for ``None`` or ``latest`` the one started last.

        *role* says what for: ``watch`` reads, ``agent`` also does what an agent may on a show that was
        opened to one, and ``artist`` does everything. Take ``artist`` only for what the artist runs.

        Raises :class:`~oblique.core.errors.ObliqueError` with ``SESSION_NOT_FOUND``, or with
        ``LIVE_CONTROL_DISABLED`` if the show does not give this role.
        """
        if role not in ROLES:
            raise ValueError(f"'{role}' is not one of {', '.join(ROLES)}.")
        found = find_session(session)
        key = None if role == "watch" else read_key(found.pid, role)
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            connection.connect(found.socket)
        except OSError as exc:
            connection.close()
            message = f"The show {found.pid} does not answer: {exc.strerror}."
            raise ObliqueError("SESSION_NOT_FOUND", message, "See 'oblique ctl --list'.") from exc
        client = cls(connection, found, timeout)
        if key is not None:
            client._present(key)
        return client

    @property
    def closed(self) -> bool:
        """Whether the connection has ended, from either side."""
        return self._closed

    def call(self, method: str, /, **params: Any) -> Any:
        """Call *method* and return its result.

        Raises :class:`~oblique.core.errors.ObliqueError` with the code the show answered, or with
        ``SESSION_LOST`` if the connection ends or no answer comes within :attr:`timeout` seconds.
        """
        number = next(self._ids)
        try:
            line = encode({"id": number, "method": method, "params": params})
        except (TypeError, ValueError) as exc:
            raise ObliqueError("BAD_REQUEST", f"{method}: {exc}") from exc
        with self._changed:
            if self._closed:
                raise self._lost()
            self._answers[number] = None
        try:
            with self._sending:
                self._socket.sendall(line)
        except OSError:
            pass  # the reader sees the end too, after the answers that still came
        with self._changed:
            answered = self._changed.wait_for(lambda: self._answers[number] or self._closed, self.timeout)
            answer = self._answers.pop(number)
        if answer is None:
            raise self._lost(None if answered else f"'{method}' got no answer within {self.timeout:g} s.")
        if answer.get("ok"):
            return answer.get("result")
        failure = answer.get("error") or {}
        raise ObliqueError(
            failure.get("code", "INTERNAL"),
            failure.get("message", "The show gave no reason."),
            failure.get("hint", ""),
            failure.get("file"),
            failure.get("line"),
            failure.get("details"),
        )

    def events(self, timeout: float | None = None) -> Iterator[Event]:
        """The events that were subscribed to, as they come, until the connection ends.

        With *timeout* it also ends once none has come for that many seconds.
        """
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._events or self._closed, timeout)
                if not self._events:
                    return
                event = self._events.popleft()
            yield event

    def close(self) -> None:
        """End the connection. The show goes on."""
        try:
            self._socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        if threading.current_thread() is not self._reader:
            self._reader.join(timeout=1.0)

    def __enter__(self) -> ControlClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _present(self, key: str) -> None:
        """Show the key before any other call. Nobody waits for the answer: calls are answered in order."""
        try:
            with self._sending:
                self._socket.sendall(encode({"id": 0, "method": "hello", "params": {"key": key}}))
        except OSError:
            pass  # as in call()

    def _lost(self, message: str | None = None) -> ObliqueError:
        message = message or f"The connection to the show {self.session.pid} has ended."
        return ObliqueError("SESSION_LOST", message, "See 'oblique ctl --list' for the running shows.")

    def _read(self) -> None:
        try:
            with self._socket, self._socket.makefile("rb") as lines:
                while line := lines.readline(MAX_LINE + 1):
                    self._take(decode(line))
        except (OSError, ObliqueError):
            pass  # what follows a broken line cannot be trusted
        finally:
            with self._changed:
                self._closed = True
                self._changed.notify_all()

    def _take(self, message: dict[str, Any]) -> None:
        with self._changed:
            if "event" in message:
                self._events.append(Event(message["event"], message.get("data") or {}))
            elif message.get("id") in self._answers:
                self._answers[message["id"]] = message
            self._changed.notify_all()
