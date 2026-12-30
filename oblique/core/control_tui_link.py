"""The panel's connection to a show: threads that connect, listen and call, so that the panel never waits.

Everything that comes back is put into :attr:`PanelLink.inbox`, which the panel empties on its own
thread. Log messages go to a callback, as there can be thousands a second.
"""

from __future__ import annotations

import itertools
import threading
from collections import deque
from collections.abc import Callable
from typing import Any, NamedTuple

from oblique.control.client import ControlClient
from oblique.core.errors import ObliqueError

_RETRY_SECONDS = 0.5  # between two tries to connect
_EVENTS = ("telemetry", "param_changed", "params_list_changed", "status", "error", "chart", "journal")


class Connected(NamedTuple):
    hello: dict[str, Any]


class Disconnected(NamedTuple):
    pass


class Answer(NamedTuple):
    """What became of a call: its result, or why it failed."""

    method: str
    result: Any
    error: ObliqueError | None
    on_result: Callable[[Any], Any] | None


class PanelLink:
    """
    Stays connected to a show and calls its methods.

    *session* is a process id, or ``None`` for whichever show was started last: when that ends, the
    next one is taken. *on_log* gets ``(level, message)`` on a thread of the link.

    The log has a connection of its own, so that a flood of it cannot push other events out of the
    show's queue.
    """

    def __init__(self, session: int | None, on_log: Callable[[str, str], None]) -> None:
        self.session = session
        self.inbox: deque[Any] = deque()  # Connected, Disconnected, Answer and client.Event
        self._on_log = on_log
        self._client: ControlClient | None = None
        self._logs: ControlClient | None = None
        self._calls: dict[Any, tuple[str, dict[str, Any], Callable | None]] = {}  # waiting, in order
        self._numbers = itertools.count()
        self._changed = threading.Condition()  # guards the two above and the clients
        self._stopped = threading.Event()
        self._threads = [threading.Thread(target=run, daemon=True) for run in (self._follow, self._send)]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def close(self) -> None:
        """Disconnect. The show goes on."""
        self._stopped.set()
        with self._changed:
            clients = (self._client, self._logs)
            self._calls.clear()
            self._changed.notify_all()
        for client in clients:
            if client is not None:
                client.close()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(timeout=1.0)

    @property
    def connected(self) -> bool:
        return self._client is not None

    def call(self, method: str, params: dict[str, Any], on_result: Callable[[Any], Any] | None = None) -> bool:
        """Queue a call. Returns False, and does nothing, without a show.

        A ``params.set`` that still waits is replaced by the next one for the same key, so that a
        dragged slider cannot fall behind.
        """
        with self._changed:
            if self._client is None:
                return False
            slot = (method, params["key"]) if method == "params.set" else next(self._numbers)
            self._calls[slot] = (method, params, on_result)
            self._changed.notify_all()
        return True

    def waiting(self, key: str) -> bool:
        """Whether a value of *key* is still to be sent."""
        with self._changed:
            return ("params.set", key) in self._calls

    def _follow(self) -> None:
        while not self._stopped.is_set():
            try:
                self._listen()
            except ObliqueError:
                pass  # no show, or it went away while we connected
            except Exception as exc:  # the panel keeps trying whatever happens
                self._on_log("ERROR", f"Connecting failed: {type(exc).__name__}: {exc}")
            finally:
                self._drop()
            self._stopped.wait(_RETRY_SECONDS)

    def _listen(self) -> None:
        """Connect, and pass events on until the connection ends."""
        client = ControlClient.connect(self.session, role="artist")
        logs = None
        try:
            logs = ControlClient.connect(client.session.pid)
            hello = client.call("hello")
            client.call("subscribe", events=list(_EVENTS))
            logs.call("subscribe", events=["log"])
        except ObliqueError:
            for half in (client, logs):
                if half is not None:
                    half.close()
            raise
        with self._changed:
            self._client, self._logs = client, logs
        if self._stopped.is_set():
            return
        threading.Thread(target=self._follow_logs, args=(logs,), daemon=True).start()
        self.inbox.append(Connected(hello))
        self.inbox.extend(client.events())  # one by one, as they come, until the end

    def _follow_logs(self, logs: ControlClient) -> None:
        for event in logs.events():
            self._on_log(str(event.data.get("level", "INFO")), str(event.data.get("message", "")))

    def _drop(self) -> None:
        with self._changed:
            clients = (self._client, self._logs)
            was_connected = self._client is not None
            self._client = self._logs = None
            self._calls.clear()  # they were meant for this show, not for the next one
        for client in clients:
            if client is not None:
                client.close()
        if was_connected:
            self.inbox.append(Disconnected())

    def _send(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._calls or self._stopped.is_set())
                if self._stopped.is_set():
                    return
                method, params, on_result = self._calls.pop(next(iter(self._calls)))
                client = self._client
            if client is None:
                continue
            try:
                self.inbox.append(Answer(method, client.call(method, **params), None, on_result))
            except ObliqueError as exc:
                self.inbox.append(Answer(method, None, exc, on_result))
