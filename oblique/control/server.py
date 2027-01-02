"""The engine's end of the control socket.

A background thread moves bytes between the clients and two kinds of queue. The render thread takes
requests from one and puts answers and events into the other, in :meth:`ControlServer.pump`, and so
never waits for a client.
"""

from __future__ import annotations

import difflib
import inspect
import math
import os
import resource
import secrets
import selectors
import socket
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict
from functools import partial
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.control import sessions
from oblique.control.audio import audio_state, audio_status
from oblique.control.protocol import (
    EVENTS,
    EXPENDABLE_EVENTS,
    LATEST_EVENTS,
    MAX_LINE,
    METHODS,
    PROTOCOL_VERSION,
    bad_request,
    decode,
    encode,
    may_call,
)
from oblique.control.ramps import FrameTime, Ramps
from oblique.core.errors import ObliqueError, as_oblique_error
from oblique.core.logger import add_log_sink, remove_log_sink, warning
from oblique.toolkit.results import to_json

if TYPE_CHECKING:
    from oblique.core.param_store import ParamStore
    from oblique.core.reload import Reloader, ReloadEvent
    from oblique.core.runner import FrameRunner

_MAX_QUEUED = 256  # messages waiting for one client
_MAX_UNANSWERED = 64  # requests of one client; it is not read from until some are answered
_MAX_LOG = 10_000  # characters of a log message that are sent
_TELEMETRY_SECONDS = 0.1
_CHANGES_SECONDS = 0.05  # between two reports of changed values
_ANSWERING_SECONDS = 0.004  # per frame; the remaining requests wait for the next one
_CLOSING_SECONDS = 0.5  # for the last messages to go out

Handler = Callable[..., Any]


def peak_memory_mb() -> float:
    """The most memory this process has held, in MB."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS, KB elsewhere
    return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)


class _Client:
    """One connection. The queue, ``events`` and ``unanswered`` are guarded by the server's lock."""

    def __init__(self, connection: socket.socket) -> None:
        self.socket = connection
        self.received = bytearray()
        self.sending = memoryview(b"")  # the rest of the message that is going out
        self.queue: deque[tuple[str | None, bytes]] = deque()  # event name, None for an answer; line
        self.events: frozenset[str] = frozenset()
        self.role = "watch"  # until it shows a key; used on the render thread only
        self.unanswered = 0  # until the answer goes out
        self.watched = 0  # what the selector looks for
        self.leaving = False  # to be closed once everything is sent
        self.gone = False

    def put(self, event: str | None, line: bytes) -> None:
        """Queue a message. When the queue is full, the oldest telemetry goes, or else the oldest event."""
        if event in LATEST_EVENTS:
            self.queue = deque(waiting for waiting in self.queue if waiting[0] != event)
        if len(self.queue) >= _MAX_QUEUED:
            for droppable in (lambda name: name in EXPENDABLE_EVENTS, lambda name: name is not None):
                oldest = next((i for i, (name, _) in enumerate(self.queue) if droppable(name)), None)
                if oldest is not None:
                    del self.queue[oldest]
                    break
        self.queue.append((event, line))


class ControlServer:
    """
    Lets local programs read and steer the show that *runner* draws, over ``~/.oblique/run/<pid>.sock``.

    Call :meth:`pump` once per frame, between two frames, on the render thread. Other modules add
    methods with :meth:`register`, publish events with :meth:`publish`, and keep what clients see of
    their state with :meth:`set_status`.

    Parameters
    ----------
    runner, store, reloader:
        The show, its values, and what loads its files again. Without a reloader there is no ``reload``.
    patch:
        The patch as it is named to clients. The reloader's by default.
    quit:
        Ends the show, for the ``quit`` method.
    listen:
        With False there is no socket. Everything else works, so that features need not ask.
    agent:
        Whether the artist lets an agent change this show: only then is there a key for one.
    now:
        Real time in seconds, for the pace of events.
    """

    def __init__(
        self,
        runner: FrameRunner,
        store: ParamStore,
        reloader: Reloader | None = None,
        *,
        patch: str | None = None,
        quit: Callable[[], None] | None = None,
        listen: bool = True,
        agent: bool = False,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.runner = runner
        self.store = store
        self.reloader = reloader
        self.patch = patch or (reloader.patch.ref if reloader is not None else "")
        self.ramps = Ramps(store)
        self._quit = quit
        self.agent = agent
        self._now = now
        self._methods: dict[str, Handler] = {}
        self._keys: dict[str, str] = {}  # by the role they give

        self._lock = threading.Lock()
        self._clients: tuple[_Client, ...] = ()  # replaced, never changed
        self._requests: deque[tuple[_Client, dict[str, Any]]] = deque()
        self._status: dict[str, Any] = {}
        self._status_lock = threading.RLock()  # held while publishing too, so that events come in order
        self._worker: ThreadPoolExecutor | None = None
        self._closed = False

        # Used on the render thread only:
        self._caller: _Client | None = None  # whose request is being answered
        self._pumped: deque[float] = deque(maxlen=61)
        self._frame_time = FrameTime(runner)
        self._changed: dict[str, _Client | None] = {}  # key of a value: who set it last, None for the show itself
        self._changes_sent = -math.inf
        self._store_version = store.version
        self._telemetry_sent = -math.inf
        self._drawing_error: tuple[Any, ...] | None = None

        self._stop_watching = store.watch(self._on_value)
        if reloader is not None:
            reloader.listeners.append(self._on_reload)
        add_log_sink(self._on_log)
        self._register_own()

        self._thread: threading.Thread | None = None
        if listen:
            try:
                self._listen()
            except BaseException:
                self._detach()
                raise

    # -- For other modules ----------------------------------------------------

    def register(self, method: str, handler: Handler) -> None:
        """Answer *method* with ``handler(**params)``, on the render thread between two frames.

        The parameters are checked against the handler's signature. It returns JSON-ready data (tuples,
        dataclasses, paths and NumPy numbers are fine too) or a future from :meth:`defer`. For an error
        it raises :class:`~oblique.core.errors.ObliqueError`.
        """
        if method in self._methods:
            raise ValueError(f"The method '{method}' is already registered.")
        self._methods[method] = handler

    @property
    def methods(self) -> list[str]:
        """The methods that are registered."""
        return list(self._methods)

    def call(self, method: str, /, **params: Any) -> Any:
        """Run *method* as if a client had called it, on the render thread. Returns what its handler does."""
        handler = self._methods.get(method)
        if handler is None:
            if method in METHODS:
                hint = f"It has {', '.join(sorted(self._methods))}."
                raise ObliqueError("METHOD_NOT_AVAILABLE", f"This show has no '{method}'.", hint)
            closest = difflib.get_close_matches(method, METHODS, n=3)
            hint = f"The closest are {', '.join(closest)}." if closest else f"The methods are {', '.join(METHODS)}."
            raise ObliqueError("METHOD_UNKNOWN", f"There is no method '{method}'.", hint)
        try:
            inspect.signature(handler).bind(**params)
        except TypeError as exc:
            raise ObliqueError("USAGE_ERROR", f"{method}: {exc}.", "See docs/control-protocol.md.") from exc
        return handler(**params)

    def defer(self, work: Callable[..., Any], *args: Any) -> Future:
        """Run slow *work* that needs no GL context on a thread. A handler may return the future as its answer."""
        if self._worker is None:
            self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="control-work")
        return self._worker.submit(work, *args)

    @contextmanager
    def tell_all(self) -> Iterator[None]:
        """Report values set inside this block to every client, also to the one whose request this is."""
        caller, self._caller = self._caller, None
        try:
            yield
        finally:
            self._caller = caller

    def publish(self, event: str, data: dict[str, Any] | None = None) -> None:
        """Send *event*, one of :data:`~oblique.control.protocol.EVENTS`, to its subscribers. Any thread may."""
        if event not in EVENTS:
            raise ValueError(f"'{event}' is missing from oblique.control.protocol.EVENTS.")
        self._send(event, data or {}, [client for client in self._clients if event in client.events])

    def wanted(self, event: str) -> bool:
        """Whether a client that is connected has subscribed to *event*."""
        return any(event in client.events for client in self._clients)

    def set_status(self, name: str, value: Any) -> None:
        """Set one entry of the show's status, such as ``audio``. Any thread may.

        If it differs from before, subscribers of ``status`` get an event with this entry. New
        subscribers first get one with all entries.
        """
        value = to_json(value)
        with self._status_lock:
            if name not in self._status or self._status[name] != value:
                self._status[name] = value
                self.publish("status", {name: value})

    @property
    def status(self) -> dict[str, Any]:
        """The status as it is now."""
        with self._status_lock:
            return dict(self._status)

    # -- The render thread ----------------------------------------------------

    def pump(self) -> None:
        """Apply the requests that have come, and publish what has changed. Never waits, never raises."""
        now = self._now()
        self._pumped.append(now)
        passed = self._frame_time.passed()
        self.ramps.advance(passed if self.runner.hold is None else math.inf)  # no time passes: what moves arrives
        for _ in range(len(self._requests)):  # those that come meanwhile wait for the next frame
            self._answer(*self._requests.popleft())
            if self._now() - now > _ANSWERING_SECONDS:
                break
        self._watch_drawing()
        if now - self._changes_sent >= _CHANGES_SECONDS and self._publish_changes():
            self._changes_sent = now
        if now - self._telemetry_sent >= _TELEMETRY_SECONDS:
            self._telemetry_sent = now
            self.set_status("audio", audio_state(self.runner))
            if self.wanted("telemetry"):
                self.publish("telemetry", self._telemetry())

    def _answer(self, client: _Client, request: dict[str, Any]) -> None:
        if client.gone:
            return
        reply = partial(self._reply, client, request.get("id"))
        self._caller = client
        try:
            method, params = request.get("method"), request.get("params") or {}
            if not isinstance(method, str) or not isinstance(params, dict):
                raise bad_request("A request needs a method, a string, and may have params, an object.")
            if method in self._methods and not may_call(client.role, method):
                raise _not_allowed(client.role, method, self.agent)
            if client.role == "agent" and method in ("take.save", "take.go"):
                params = {**params, "by": "agent"}  # the journal is where the artist's own words are told apart
            result = self.call(method, **params)
        except Exception as exc:
            reply(error=self._failure(exc))
            return
        finally:
            self._caller = None
        if isinstance(result, Future):
            result.add_done_callback(lambda done: self._reply_later(done, reply))
        else:
            reply(result=result)

    def _reply_later(self, done: Future, reply: Callable[..., None]) -> None:
        try:
            result = done.result()
        except Exception as exc:
            reply(error=self._failure(exc))
        else:
            reply(result=result)

    @staticmethod
    def _failure(exc: Exception) -> ObliqueError:
        if not isinstance(exc, ObliqueError):
            warning(f"A control method failed: {type(exc).__name__}: {exc}")
        return as_oblique_error(exc, debug=True)

    def _publish_changes(self) -> bool:
        """Report the values that were set. Whoever set one last knows it already and is left out."""
        changed, self._changed = self._changed, {}
        for client in self._clients if changed else ():
            if "param_changed" in client.events:
                values = {
                    key: self.store.get(key)
                    for key, setter in changed.items()
                    if setter is not client and key in self.store
                }
                if values:
                    self._send("param_changed", {"values": values}, [client])
        listed = self.store.version != self._store_version
        if listed:
            self._store_version = self.store.version
            self.publish("params_list_changed")
        return bool(changed) or listed

    def _watch_drawing(self) -> None:
        """Report an error of the patch when it first shows, and when it is over."""
        last = self.runner.last
        failure = last.error if last is not None else None
        key = None if failure is None else (failure.code, failure.file, failure.line)
        if key == self._drawing_error:
            return
        self._drawing_error = key
        if failure is not None:
            self._publish_error(failure)
        else:
            self.set_status("error", None)

    def _publish_error(self, failure: ObliqueError) -> None:
        self.publish("error", failure.to_dict())
        self.set_status("error", failure.to_dict())

    def _telemetry(self) -> dict[str, Any]:
        last = self.runner.last
        stats = last.stats if last is not None else None
        return {
            "frame": last.frame.index if last is not None else 0,
            "t": last.frame.t if last is not None else 0.0,
            "fps": self.fps,
            "frame_ms_p50": stats.interval_p50_ms if stats else 0.0,
            "frame_ms_p99": stats.interval_p99_ms if stats else 0.0,
            "dropped": stats.dropped if stats else 0,
            "draw_ms": stats.frame_ms if stats else 0.0,
            "audio_lag_ms": stats.audio_lag_ms if stats else 0.0,
            "memory_peak_mb": peak_memory_mb(),
        }

    @property
    def fps(self) -> float:
        """Frames per second over the last 60 frames, 0 before the second."""
        times = self._pumped
        return (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 0.0

    def _on_value(self, key: str, value: float) -> None:
        self._changed[key] = self._caller

    def _on_reload(self, event: ReloadEvent) -> None:
        state = event.kind.removeprefix("reload_")
        self.set_status("reload", {"state": state, "ms": None if event.seconds is None else event.seconds * 1000.0})
        if event.error is not None:
            self._publish_error(event.error)
        elif state == "ok":
            self._drawing_error = None
            self.set_status("error", None)

    def _on_log(self, level: str, message: str) -> None:
        if self.wanted("log"):
            self.publish("log", {"level": level, "message": message[:_MAX_LOG]})

    # -- The methods of this package ------------------------------------------

    def _register_own(self) -> None:
        self.register("hello", self._hello)
        self.register("subscribe", self._subscribe)
        self.register("params.list", self._params_list)
        self.register("params.set", self._params_set)
        self.register("params.reset", self._params_reset)
        self.register("params.widen", self._params_widen)
        self.register("frame.grab", self._frame_grab)
        self.register("stats.get", self._stats_get)
        if self.reloader is not None:
            self.register("reload", self._reload)
        if self._quit is not None:
            self.register("quit", self._end)

    def _hello(self, key: str | None = None) -> dict[str, Any]:
        if key is not None and self._caller is not None:
            self._caller.role = self._role_of(key)
        try:
            version = metadata.version("oblique")
        except metadata.PackageNotFoundError:
            version = "unknown"
        return {
            "protocol": PROTOCOL_VERSION,
            "version": version,
            "patch": self.patch,
            "pid": os.getpid(),
            "size": self.runner.size,
            "fps": self.runner.clock.fps,
            "agent": self.agent,
            "role": "artist" if self._caller is None else self._caller.role,
        }

    def _role_of(self, key: Any) -> str:
        shown = str(key).encode()
        for role, known in self._keys.items():
            if secrets.compare_digest(shown, known.encode()):
                return role
        raise ObliqueError("LIVE_CONTROL_DISABLED", "This is not a key of this show.", "Leave it out to watch.")

    def _subscribe(self, events: list[str]) -> None:
        if not isinstance(events, list) or not all(isinstance(event, str) for event in events):
            raise ObliqueError("USAGE_ERROR", "events must be a list of names.", f"The events: {', '.join(EVENTS)}.")
        unknown = [event for event in events if event not in EVENTS]
        if unknown:
            raise ObliqueError("USAGE_ERROR", f"No event is called '{unknown[0]}'.", f"There are {', '.join(EVENTS)}.")
        client = self._caller
        if client is None:
            raise ObliqueError("USAGE_ERROR", "Only a client can subscribe.")
        with self._status_lock:
            is_new = "status" in events and "status" not in client.events
            client.events = frozenset(events)
            if is_new:
                self._send("status", self._status, [client])

    def _params_list(self) -> list[dict[str, Any]]:
        from oblique.toolkit.params import ParamInfo

        return [
            {**asdict(ParamInfo.of(entry)), "step": entry.step, "group": entry.group, "shown": entry.shown}
            | {"set": entry.overridden, "widens": entry.widens}
            for entry in self.store.all_entries()
        ]

    def _params_set(self, key: str, value: float, ramp_s: float = 0.0) -> dict[str, Any]:
        entry = self.store.entry(key if isinstance(key, str) else repr(key))
        value, ramp_s = number("value", value), number("ramp_s", ramp_s, minimum=0.0)
        self.ramps.start({key: value}, ramp_s)
        if ramp_s > 0:
            value = max(entry.min, min(entry.max, value))
        return {"key": key, "value": entry.value if ramp_s == 0 else value}

    def _params_reset(self, keys: list[str]) -> dict[str, Any]:
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise ObliqueError("USAGE_ERROR", "keys must be a list of keys.")
        entries = [self.store.entry(key) for key in keys]
        with self.tell_all():  # the client does not know the patch's own values
            for entry in entries:
                self.store.clear(entry.key)
        return {"values": {entry.key: entry.value for entry in entries}}

    def _params_widen(self, key: str, to: float) -> dict[str, Any]:
        entry = self.store.widen(key if isinstance(key, str) else repr(key), number("to", to))
        return {"key": key, "min": entry.min, "max": entry.max}

    def _reload(self) -> None:
        self.reloader.request()

    def _end(self) -> None:
        self._quit()

    def _frame_grab(self, path: str | None = None, max_width: int | None = None) -> Future:
        from oblique.toolkit.session import output_file

        if max_width is not None:
            max_width = int(number("max_width", max_width, minimum=1.0))
        if path is not None and (not isinstance(path, str) or not path.lower().endswith(".png")):
            raise ObliqueError("USAGE_ERROR", f"path must be a string that ends in .png, got {path!r}.")
        new_only = path is not None and self._caller is not None and self._caller.role != "artist"
        if new_only:
            _refuse_to_replace(Path(path).expanduser())
        target = output_file("grab", None, "frame.png", path)
        picture = self.runner.present
        t = self.runner.last.frame.t if self.runner.last is not None else 0.0
        return self.defer(write_png, picture.read(), picture.size, picture.dtype, target, max_width, t, new_only)

    def _stats_get(self, profile: bool | None = None) -> dict[str, Any]:
        profiler = self.runner.profiler
        if profile is not None:
            if not isinstance(profile, bool):
                raise ObliqueError("USAGE_ERROR", "profile must be true or false.")
            if self._caller is not None and self._caller.role == "watch":  # measuring slows the show
                raise _not_allowed("watch", "stats.get with profile", self.agent)
            if profile and not profiler.enabled:
                profiler.enable()
            elif not profile and profiler.enabled:
                profiler.disable()
        return {
            "telemetry": self._telemetry(),
            "frame": None if self.runner.last is None else self.runner.last.stats,
            "profiler": {"enabled": profiler.enabled, **profiler.snapshot()},
            "audio": audio_status(self.runner),
        }

    # -- Queues between the threads -------------------------------------------

    def _send(self, event: str, data: dict[str, Any], clients: list[_Client]) -> None:
        if not clients or self._closed:
            return
        try:
            line = encode({"event": event, "data": to_json(data)})
        except (TypeError, ValueError):
            return  # one that cannot be sent is no reason to disturb the show
        with self._lock:
            for client in clients:
                client.put(event, line)
        self._wake()

    def _reply(self, client: _Client, number: Any, *, result: Any = None, error: ObliqueError | None = None) -> None:
        try:
            if error is None:
                line = encode({"id": number, "ok": True, "result": to_json({} if result is None else result)})
            else:
                line = encode({"id": number, "ok": False, "error": to_json(error.to_dict())})
        except (TypeError, ValueError) as exc:
            failure = ObliqueError("INTERNAL", f"The answer cannot be sent: {exc}")
            line = encode({"id": None if len(str(number)) > 1000 else number, "ok": False, "error": failure.to_dict()})
        with self._lock:
            client.put(None, line)
        self._wake()

    def _wake(self) -> None:
        if self._thread is None or self._awake:
            return
        self._awake = True
        try:
            self._wake_end.send(b"\0")
        except OSError:
            pass  # closed, or already full of wake-ups

    # -- The background thread ------------------------------------------------

    def _listen(self) -> None:
        sessions.make_run_dir()
        sessions.remove_stale()
        pid = os.getpid()
        sessions.remove_session(pid)  # of an earlier process with this id
        path = str(sessions.session_files(pid)[0])
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(path)
            os.chmod(path, 0o600)
            listener.listen(64)
            listener.setblocking(False)
            self._keys = sessions.write_keys(pid, self.agent)
            sessions.write_session(sessions.Session(pid, self.patch, time.time(), path, PROTOCOL_VERSION, self.agent))
        except BaseException:
            listener.close()
            sessions.remove_session(pid)
            raise
        self._pid = pid
        self._listener = listener
        self._awake = False
        self._wake_end, self._woken_end = socket.socketpair()
        self._wake_end.setblocking(False)
        self._woken_end.setblocking(False)
        self._selector = selectors.DefaultSelector()
        self._selector.register(listener, selectors.EVENT_READ)
        self._selector.register(self._woken_end, selectors.EVENT_READ)
        self._thread = threading.Thread(target=self._serve, name="control-server", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        deadline = None
        while True:
            for key, ready in self._selector.select(None if deadline is None else 0.02):
                self._take_in(key, ready)
            for client in self._clients:
                self._transmit(client)
                self._watch(client)
            if self._closed:
                deadline = deadline or time.monotonic() + _CLOSING_SECONDS
                waiting = any(client.sending or client.queue for client in self._clients)
                if not waiting or time.monotonic() > deadline:
                    break
        for client in self._clients:
            self._drop(client)
        self._selector.close()
        for end in (self._listener, self._wake_end, self._woken_end):
            end.close()

    def _take_in(self, key: selectors.SelectorKey, ready: int) -> None:
        if key.fileobj is self._woken_end:
            self._drain_wakeups()
        elif key.fileobj is self._listener:
            self._accept()
        elif ready & selectors.EVENT_READ:
            self._receive(key.data)

    def _drain_wakeups(self) -> None:
        try:
            while self._woken_end.recv(4096):
                pass
        except OSError:
            pass
        self._awake = False  # before the queues are looked at, so that nothing put in from now on is missed

    def _accept(self) -> None:
        try:
            connection, _ = self._listener.accept()
        except OSError:
            time.sleep(0.05)  # out of file descriptors, most likely; the client is still there afterwards
            return
        connection.setblocking(False)
        with self._lock:
            self._clients = (*self._clients, _Client(connection))

    def _receive(self, client: _Client) -> None:
        try:
            data = client.socket.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._drop(client)
            return
        client.received += data
        *lines, rest = client.received.split(b"\n")
        too_long = max(map(len, (*lines, rest))) >= MAX_LINE
        client.received = rest
        for line in lines if not too_long else ():
            if line.strip():
                self._take(client, bytes(line))
        if too_long:
            client.received = bytearray()
            client.leaving = True  # where the next message starts is not known
            client.unanswered += 1
            self._reply(client, None, error=bad_request(f"A line is longer than {MAX_LINE} bytes."))

    def _take(self, client: _Client, line: bytes) -> None:
        with self._lock:
            client.unanswered += 1
        try:
            request = decode(line)
        except ObliqueError as exc:
            self._reply(client, None, error=exc)
        else:
            self._requests.append((client, request))

    def _transmit(self, client: _Client) -> None:
        """Send what the socket takes."""
        while not client.gone:
            if not client.sending:
                with self._lock:
                    if not client.queue:
                        break
                    event, line = client.queue.popleft()
                    if event is None:
                        client.unanswered -= 1
                client.sending = memoryview(line)
            try:
                client.sending = client.sending[client.socket.send(client.sending) :]
            except BlockingIOError:
                return
            except OSError:
                self._drop(client)
        if client.leaving:
            self._drop(client)

    def _watch(self, client: _Client) -> None:
        """Tell the selector what to wait for."""
        if client.gone:
            return
        wanted = selectors.EVENT_WRITE if client.sending else 0
        if client.unanswered < _MAX_UNANSWERED and not client.leaving:
            wanted |= selectors.EVENT_READ
        if wanted == client.watched:
            return
        if not client.watched:
            self._selector.register(client.socket, wanted, client)
        elif not wanted:
            self._selector.unregister(client.socket)
        else:
            self._selector.modify(client.socket, wanted, client)
        client.watched = wanted

    def _drop(self, client: _Client) -> None:
        if client.gone:
            return
        client.gone = True
        if client.watched:
            self._selector.unregister(client.socket)
        client.socket.close()
        with self._lock:
            self._clients = tuple(other for other in self._clients if other is not client)

    # -- The end --------------------------------------------------------------

    def _detach(self) -> None:
        remove_log_sink(self._on_log)
        self._stop_watching()
        self.ramps.close()
        if self.reloader is not None and self._on_reload in self.reloader.listeners:
            self.reloader.listeners.remove(self._on_reload)

    def close(self) -> None:
        """Let the last messages out, end every connection and remove the files."""
        if self._closed:
            return
        self._detach()
        if self._worker is not None:
            self._worker.shutdown()
        self._closed = True
        if self._thread is None:
            return
        self._awake = False
        self._wake()
        self._thread.join(timeout=2 * _CLOSING_SECONDS)
        sessions.remove_session(self._pid)


def number(name: str, value: Any, *, minimum: float = -math.inf) -> float:
    """*value* as a float, for a handler. Raises :class:`~oblique.core.errors.ObliqueError` if it is none."""
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
        least = f" of at least {minimum:g}" if minimum > -math.inf else ""
        raise ObliqueError("USAGE_ERROR", f"{name} must be a number{least}, got {value!r}.")
    return float(value)


def switch(on: bool | None, now: bool) -> bool:
    """What a switch that is *now* on or off is set to by *on*, a handler's parameter: ``None`` turns it over."""
    if on is None:
        return not now
    if not isinstance(on, bool):
        raise ObliqueError("USAGE_ERROR", f"on must be true or false, got {on!r}.")
    return on


def _not_allowed(role: str, method: str, agent: bool) -> ObliqueError:
    if role == "agent":
        message, hint = f"An agent may not call {method}.", "It is the artist's to do."
    else:
        message = f"This connection may watch the show, not call {method}."
        hint = (
            "Connect as the agent the artist opened it to."
            if agent
            else "The artist opens a show to an agent with 'oblique live <patch> --with-agent'."
        )
    return ObliqueError("LIVE_CONTROL_DISABLED", message, hint)


def _refuse_to_replace(path: Path) -> None:
    if path.is_symlink() or path.exists() or not path.parent.is_dir():
        problem = "is there already" if path.is_symlink() or path.exists() else "is in no folder that exists"
        message = f"'{path}' {problem}. Only the artist's connection may replace files and make folders."
        raise ObliqueError("EXPORT_FAILED", message, "Name a new file, or leave path out.")


def write_png(
    data: bytes,
    size: tuple[int, int],
    dtype: str,
    path: Path,
    max_width: int | None,
    t: float = 0.0,
    new_only: bool = False,
) -> dict[str, Any]:
    """Write a picture that was read from a target. With *new_only* a file that is there stays, and this fails."""
    from oblique.core.targets import unpack_pixels
    from oblique.toolkit.session import save_image

    if new_only:
        try:
            path.touch(exist_ok=False)  # checked again, as it may have come since
        except OSError as exc:
            raise ObliqueError("EXPORT_FAILED", f"Cannot create '{path}': {exc}", "Name a new file.") from exc
    pixels = unpack_pixels(data, size, dtype)[::-1]  # OpenGL has the bottom row first
    if max_width is None or size[0] <= max_width:
        save_image(pixels, path)
    else:
        size = _save_smaller(pixels, path, max_width)
    return {"path": str(path), "width": size[0], "height": size[1], "t": t}


def _save_smaller(pixels: Any, path: Path, width: int) -> tuple[int, int]:
    import numpy as np
    from PIL import Image

    from oblique.toolkit.session import save_image

    image = Image.fromarray((np.clip(pixels, 0.0, 1.0) * 255).astype(np.uint8))
    size = (width, max(1, round(image.height * width / image.width)))
    small = image.resize(size, Image.Resampling.LANCZOS)
    save_image((np.asarray(small, dtype=np.float32) + 0.5) / 255.0, path)  # which rounds down
    return size
