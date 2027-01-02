"""The control server over a real socket, with a runner that has no window."""

from __future__ import annotations

import contextlib
import json
import os
import select
import socket
import stat
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from oblique.control import protocol, sessions
from oblique.control.client import ControlClient, Event
from oblique.control.server import ControlServer
from oblique.core import live_api, logger, renderer
from oblique.core.errors import ObliqueError
from oblique.core.param_store import ParamStore
from oblique.core.patch_loader import load_patch
from oblique.core.reload import Reloader
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from tests.utils.waiting import wait_until

REFERENCE = Path(__file__).resolve().parents[1] / "reference_patches"
CHAIN = str(REFERENCE / "ref_chain.py")
KEY = "level.contrast"
FPS = 50


class Stage:
    """A runner, its server and clients. Everything but the clients' calls is on this thread."""

    def __init__(self, ctx, ref: str = CHAIN, start: float = 0.0, **options) -> None:
        renderer.set_ctx(ctx)
        self.store = ParamStore()
        with self.store.rebuild():
            self.loaded = load_patch(ref, 64, 36)
        self.runner = FrameRunner(self.loaded.patch, OfflineClock(start, FPS), ctx=ctx, size=(64, 36))
        self.quits = 0
        self.reloader = Reloader(self.runner, self.loaded, [Path(ref).parent], sound=False, interval=None)
        self.server = ControlServer(self.runner, self.store, self.reloader, quit=self._quit, **options)
        self.clients: list[ControlClient] = []
        self._calls = ThreadPoolExecutor()

    def _quit(self) -> None:
        self.quits += 1

    def close(self) -> None:
        self.server.close()
        for client in self.clients:
            client.close()
        self._calls.shutdown()
        self.reloader.close()
        self.runner.release()

    def connect(self, *events: str, role: str = "artist") -> ControlClient:
        client = ControlClient.connect(role=role)
        self.clients.append(client)
        if events:
            self.call(client, "subscribe", events=list(events))
        return client

    def frame(self) -> None:
        self.server.pump()
        self.reloader.poll()
        self.runner.step()

    def until(self, done: Callable[[], object], draw: bool = False) -> None:
        deadline = time.monotonic() + 20
        while not done():
            assert time.monotonic() < deadline, "nothing came"
            self.frame() if draw else self.server.pump()
            time.sleep(0.002)

    def call(self, client: ControlClient, method: str, **params):
        """The result of a call, answered without drawing a frame."""
        future = self._calls.submit(client.call, method, **params)
        self.until(future.done)
        return future.result()

    def refused(self, client: ControlClient, method: str, **params) -> str:
        with pytest.raises(ObliqueError) as caught:
            self.call(client, method, **params)
        return caught.value.code

    def event(self, client: ControlClient, name: str, draw: bool = False) -> dict:
        """The next event of that *name*."""
        found: list[Event] = []

        def look() -> bool:
            found.extend(event for event in client.events(timeout=0) if event.name == name)
            return bool(found)

        self.until(look, draw)
        return found[0].data


@pytest.fixture
def open_stage(gpu) -> Iterator[Callable[..., Stage]]:
    with contextlib.ExitStack() as stack:

        def make(*args, **options) -> Stage:
            stage = Stage(gpu, *args, **options)
            stack.callback(stage.close)
            return stage

        yield make


@pytest.fixture
def stage(open_stage) -> Stage:
    return open_stage()


def raw_connection() -> socket.socket:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(10)
    connection.connect(sessions.find_session().socket)
    return connection


# -- Each method --------------------------------------------------------------


def test_hello(stage) -> None:
    answer = stage.call(stage.connect(), "hello")
    assert answer == {
        "protocol": 1,
        "version": answer["version"],
        "patch": CHAIN,
        "pid": os.getpid(),
        "size": [64, 36],
        "fps": FPS,
        "agent": False,
        "role": "artist",
    }


def test_params_list(stage) -> None:
    from oblique.toolkit import list_params

    listed = stage.call(stage.connect(), "params.list")
    extra = ("step", "group", "shown", "set", "widens")
    assert [{k: v for k, v in entry.items() if k not in extra} for entry in listed] == [
        entry for entry in list_params(patch=CHAIN).to_dict()["params"]
    ]
    assert all(set(extra) <= set(entry) for entry in listed)


def test_a_value_set_by_one_client_reaches_the_other_and_the_next_frame(stage) -> None:
    one, other = stage.connect("param_changed"), stage.connect("param_changed")
    stage.frame()
    before = read_pixels(stage.runner.present)

    assert stage.call(one, "params.set", key=KEY, value=1.9) == {"key": KEY, "value": 1.9}
    assert stage.store.get(KEY) == 1.9
    stage.runner.step()  # the frame right after the pump that answered

    assert not np.array_equal(read_pixels(stage.runner.present), before)
    assert stage.event(other, "param_changed") == {"values": {KEY: 1.9}}
    assert list(one.events(timeout=0.1)) == []  # it knows


def test_the_show_itself_changing_a_value_reaches_every_client(stage) -> None:
    clients = [stage.connect("param_changed"), stage.connect("param_changed")]
    stage.store.set(KEY, 1.5)
    assert [stage.event(client, "param_changed") for client in clients] == [{"values": {KEY: 1.5}}] * 2


def test_params_set_moves_a_value_into_its_range_and_refuses_what_is_no_number(stage) -> None:
    client = stage.connect()
    top = stage.store.entry(KEY).max
    assert stage.call(client, "params.set", key=KEY, value=1e9)["value"] == top
    assert stage.call(client, "params.set", key=KEY, value=1e9, ramp_s=1)["value"] == top
    assert stage.refused(client, "params.set", key="nope", value=1) == "PARAM_UNKNOWN"
    assert stage.refused(client, "params.set", key=["a"], value=1) == "PARAM_UNKNOWN"
    assert stage.refused(client, "params.set", key=KEY, value="1") == "USAGE_ERROR"
    assert stage.refused(client, "params.set", key=KEY, value=1, ramp_s=-1) == "USAGE_ERROR"
    assert stage.refused(client, "params.set", key=KEY) == "USAGE_ERROR"
    assert stage.refused(client, "params.set", key=KEY, value=1, more=2) == "USAGE_ERROR"


def test_a_ramp_follows_the_time_of_the_frames(stage) -> None:
    client = stage.connect()
    stage.call(client, "params.set", key=KEY, value=1.0)
    stage.call(client, "params.set", key=KEY, value=2.0, ramp_s=1.0)
    for _ in range(FPS // 2):
        stage.frame()
    stage.server.pump()
    assert stage.store.get(KEY) == pytest.approx(1.5)
    stage.server.pump()  # no frame between: no time has passed
    assert stage.store.get(KEY) == pytest.approx(1.5)
    for _ in range(FPS // 2 + 1):
        stage.frame()
    assert stage.store.get(KEY) == 2.0
    assert len(stage.server.ramps) == 0


def test_frame_grab_is_what_is_shown(stage, tmp_path) -> None:
    client = stage.connect()
    stage.frame()
    shown = (np.clip(read_pixels(stage.runner.present)[::-1], 0.0, 1.0) * 255).astype(np.uint8)
    assert shown.max() > 100

    answer = stage.call(client, "frame.grab", path=str(tmp_path / "now.png"))
    assert answer == {"path": str(tmp_path / "now.png"), "width": 64, "height": 36, "t": 0.0}
    np.testing.assert_array_equal(np.asarray(Image.open(answer["path"])), shown)

    small = stage.call(client, "frame.grab", path=str(tmp_path / "small.png"), max_width=32)
    expected = Image.fromarray(shown).resize((32, 18), Image.Resampling.LANCZOS)
    np.testing.assert_array_equal(np.asarray(Image.open(small["path"])), np.asarray(expected))

    assert stage.refused(client, "frame.grab", path=str(tmp_path / "now.jpg")) == "USAGE_ERROR"
    assert stage.refused(client, "frame.grab", max_width=0) == "USAGE_ERROR"
    assert stage.refused(client, "frame.grab", path="/proc/nowhere/now.png") == "EXPORT_FAILED"


def test_frame_grab_without_a_path(stage, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path(stage.call(stage.connect(), "frame.grab")["path"])
    assert path.is_file() and path.is_relative_to(tmp_path / ".oblique" / "out")


def test_stats_get(stage) -> None:
    client = stage.connect()
    assert stage.call(client, "stats.get")["frame"] is None
    assert stage.call(client, "stats.get", profile=True)["profiler"]["enabled"] is True
    for _ in range(3):
        stage.frame()

    stats = stage.call(client, "stats.get", profile=False)

    assert stats["telemetry"]["frame"] == 2 and stats["telemetry"]["t"] == pytest.approx(2 / FPS)
    assert stats["frame"]["frame_ms"] > 0
    assert stats["profiler"]["enabled"] is False and stats["profiler"]["passes"]
    assert stats["audio"]["state"] == "none"


def test_reload_reports_its_outcome(open_stage, tmp_path) -> None:
    patch = tmp_path / "patch.py"
    patch.write_text(Path(CHAIN).read_text())
    stage = open_stage(str(patch))
    client = stage.connect("status", "error", "params_list_changed")
    before = stage.runner.patch

    assert stage.call(client, "reload") == {}
    stage.until(lambda: stage.server.status.get("reload", {}).get("state") == "ok", draw=True)
    assert stage.runner.patch is not before
    states = [e.data["reload"]["state"] for e in client.events(timeout=0.2) if "reload" in e.data]
    assert states == ["started", "ok"]

    patch.write_text("def oblique_patch(width, height)\n")
    stage.call(client, "reload")
    failure = stage.event(client, "error", draw=True)
    assert (Path(failure["file"]).name, failure["line"]) == ("patch.py", 1)
    assert stage.server.status["reload"]["state"] == "failed"
    assert stage.server.status["error"]["code"] == failure["code"]


def test_quit(stage) -> None:
    assert stage.call(stage.connect(), "quit") == {}
    assert stage.quits == 1


def test_subscribe(stage) -> None:
    client = stage.connect("telemetry")
    assert stage.event(client, "telemetry", draw=True)["fps"] >= 0
    stage.call(client, "subscribe", events=[])
    list(client.events(timeout=0))
    stage.server.publish("telemetry", {})
    assert list(client.events(timeout=0.1)) == []
    assert stage.refused(client, "subscribe", events=["nope"]) == "USAGE_ERROR"
    assert stage.refused(client, "subscribe", events="telemetry") == "USAGE_ERROR"


def test_methods_of_other_packages_are_not_available(stage) -> None:
    client = stage.connect()
    missing = [method for method in protocol.METHODS if method not in stage.server.methods]
    assert "scene.go" in missing or "scene.go" in stage.server.methods
    assert {stage.refused(client, method) for method in missing} == {"METHOD_NOT_AVAILABLE"}
    assert stage.refused(client, "param.set") == "METHOD_UNKNOWN"


# -- For other modules --------------------------------------------------------


def test_registered_methods(stage, capsys) -> None:
    client = stage.connect()
    stage.server.register("test.add", lambda a, b=1: {"sum": np.float32(a + b), "nan": float("nan")})
    stage.server.register("test.later", lambda: stage.server.defer(lambda: (1, 2)))
    stage.server.register("test.fails", lambda: 1 / 0)
    stage.server.register("test.odd", lambda: "x" * protocol.MAX_LINE)

    assert stage.call(client, "test.add", a=2) == {"sum": 3.0, "nan": None}
    assert stage.server.call("test.add", a=2, b=2)["sum"] == 4.0
    assert stage.call(client, "test.later") == [1, 2]
    assert stage.refused(client, "test.fails") == "INTERNAL"
    assert stage.refused(client, "test.odd") == "INTERNAL"
    assert stage.call(client, "hello")["protocol"] == 1  # still there
    with pytest.raises(ValueError, match="already"):
        stage.server.register("hello", lambda: None)
    with pytest.raises(ValueError, match="EVENTS"):
        stage.server.publish("nope")


def test_status_comes_whole_first_and_then_as_it_changes(stage) -> None:
    stage.server.set_status("midi", {"pad": "ok"})
    client = stage.connect("status")
    assert stage.event(client, "status")["midi"] == {"pad": "ok"}
    stage.server.set_status("midi", {"pad": "ok"})
    stage.server.set_status("midi", {"pad": "lost"})
    assert stage.event(client, "status") == {"midi": {"pad": "lost"}}


def test_an_error_of_the_patch_is_reported_until_it_is_over(open_stage) -> None:
    stage = open_stage(str(REFERENCE / "ref_faulty.py"), start=4.98)
    client = stage.connect("error", "status")
    failure = stage.event(client, "error", draw=True)
    assert failure["code"] == "PATCH_TICK_FAILED" and Path(failure["file"]).name == "ref_faulty.py"
    for _ in range(5):
        stage.frame()
    assert [event for event in client.events(timeout=0.1) if event.name == "error"] == []  # once
    assert stage.server.status["error"] == failure

    stage.runner.clock.seek(9.0)
    stage.until(lambda: stage.server.status["error"] is None, draw=True)


def test_log_and_list_events(stage) -> None:
    client = stage.connect("log", "params_list_changed")
    logger.info("hello there")
    # The first line a process logs comes after the logger's own, and both can arrive together.
    seen = []

    def arrived() -> bool:
        seen.extend(event.data for event in client.events(timeout=0) if event.name == "log")
        return {"level": "INFO", "message": "hello there"} in seen

    stage.until(arrived)
    stage.store.register("size", group="mine")
    assert stage.event(client, "params_list_changed") == {}
    stage.store.register("size", group="mine")  # as a patch does that makes a slider in its tick
    time.sleep(0.06)
    stage.server.pump()
    assert list(client.events(timeout=0.1)) == []


# -- Clients that misbehave ---------------------------------------------------


def test_a_client_that_never_reads_costs_no_frame_time(stage) -> None:
    stage.call(stage.connect(), "stats.get")
    reader = stage.connect("telemetry")
    data = {f"value_{i}": 0.1 * i for i in range(12)}

    def publish(count: int) -> tuple[float, float]:
        """Mean and 99th percentile seconds a frame loses to its events."""
        taken = []
        for _ in range(count):
            began = time.perf_counter()
            stage.server.publish("telemetry", data)
            stage.server.pump()
            taken.append(time.perf_counter() - began)
        return float(np.mean(taken)), float(np.percentile(taken, 99))

    publish(500)
    without = publish(10_000)
    with raw_connection() as stuck:
        stuck.sendall(protocol.encode({"id": 1, "method": "subscribe", "params": {"events": ["telemetry"]}}))
        stage.until(lambda: sum("telemetry" in client.events for client in stage.server._clients) == 2)
        within = publish(10_000)

        slowest = max(stage.server._clients, key=lambda client: len(client.queue))
        assert 200 <= len(slowest.queue) <= 256
        list(reader.events(timeout=0.1))
        stage.server.publish("telemetry", {"last": 1})
        assert stage.event(reader, "telemetry")

    print(f"ms per frame: {without[0] * 1e3:.3f} mean, {without[1] * 1e3:.3f} p99 without; ", end="")
    print(f"{within[0] * 1e3:.3f} mean, {within[1] * 1e3:.3f} p99 with a client that never reads")
    assert within[0] - without[0] < 0.0005  # seconds: 3% of a frame at 60 fps


def test_a_full_queue_drops_telemetry_before_anything_else(stage) -> None:
    with raw_connection() as stuck:
        events = ["telemetry", "error"]
        stuck.sendall(protocol.encode({"id": 1, "method": "subscribe", "params": {"events": events}}))
        stage.until(lambda: any(client.events for client in stage.server._clients))
        for number in range(100):
            stage.server.publish("error", {"number": number})
        for _ in range(3000):
            stage.server.publish("telemetry", {"filler": "x" * 500})
        stage.server.publish("error", {"number": 100})
        got = []
        with stuck.makefile("rb") as lines:
            while got[-1:] != [100]:
                message = json.loads(lines.readline())
                if message.get("event") == "error":
                    got.append(message["data"]["number"])
    assert got == list(range(101))


def test_bad_lines(stage) -> None:
    with raw_connection() as connection, connection.makefile("rb") as answers:

        def ask(line: bytes) -> dict:
            connection.sendall(line)
            stage.until(lambda: select.select([connection], [], [], 0)[0])
            return json.loads(answers.readline())

        for line in (b"nonsense\n", b"[1]\n", b'{"id": 3}\n', b'{"method": "hello", "params": [1]}\n', b"\xff\n"):
            assert ask(line)["error"]["code"] == "BAD_REQUEST"
        bad = b'{"id": 4, "method": "params.set", "params": {"key": "level.contrast", "value": NaN}}\n'
        assert ask(bad)["error"]["code"] == "BAD_REQUEST"
        assert ask(b'\n{"id": "x", "method": "hello"}\n')["id"] == "x"

    with raw_connection() as connection, connection.makefile("rb") as answers:
        connection.sendall(b"x" * (protocol.MAX_LINE + 10))
        assert json.loads(answers.readline())["error"]["code"] == "BAD_REQUEST"
        assert answers.readline() == b""  # closed
    assert stage.call(stage.connect(), "hello")["protocol"] == 1


def test_a_flood_of_requests_is_answered_in_order(stage) -> None:
    count = 1000
    with raw_connection() as connection, connection.makefile("rb") as answers:
        flood = b"".join(protocol.encode({"id": i, "method": "hello"}) for i in range(count))
        with ThreadPoolExecutor() as pool:
            sent = pool.submit(connection.sendall, flood)
            read = pool.submit(lambda: [json.loads(answers.readline())["id"] for _ in range(count)])
            stage.until(read.done)
            sent.result()
    assert read.result() == list(range(count))


def test_a_client_that_leaves_is_forgotten(stage) -> None:
    client = stage.connect("telemetry")
    client.close()
    stage.until(lambda: not stage.server._clients)
    with pytest.raises(ObliqueError, match="ended") as caught:
        client.call("hello")
    assert caught.value.code == "SESSION_LOST"


# -- The files, and the end ---------------------------------------------------


def test_the_files_are_private_and_go_with_the_show(open_stage) -> None:
    stage = open_stage()
    path, description = sessions.session_files(os.getpid())
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    written = json.loads(description.read_text())
    assert (written["pid"], written["patch"], written["socket"]) == (os.getpid(), CHAIN, str(path))
    assert written["started"] == pytest.approx(time.time(), abs=60)

    client = stage.connect()
    asked = []
    stage.server._methods["scene.list"] = lambda: asked.append(True) or {"said": "bye"}
    connection = raw_connection()
    connection.sendall(protocol.encode({"id": 1, "method": "scene.list"}))
    wait_until(lambda: stage.server.pump() or asked)  # a frame can end before its last request is answered
    stage.server.close()  # the answer still goes out
    with connection, connection.makefile("rb") as answers:
        assert json.loads(answers.readline())["result"] == {"said": "bye"}
    assert list(client.events()) == [] and client.closed
    assert not path.exists() and not description.exists()


def test_without_a_socket_everything_else_works(open_stage) -> None:
    stage = open_stage(listen=False)
    assert not any(path.exists() for path in sessions.session_files(os.getpid()))
    stage.server.publish("telemetry", {})
    stage.frame()
    assert stage.server.call("params.set", key=KEY, value=1.5)["value"] == 1.5
    with pytest.raises(ObliqueError) as caught:
        ControlClient.connect()
    assert caught.value.code == "SESSION_NOT_FOUND"


def test_a_server_leaves_nothing_hanging(gpu) -> None:
    sinks, stage = len(logger._log_sinks), Stage(gpu)
    stage.close()
    assert len(logger._log_sinks) == sinks
    assert stage.store._watchers == [] and stage.reloader.listeners == []
    assert live_api._slider_fn is None


# -- Who may do what ----------------------------------------------------------


def key_file(role: str) -> Path:
    return sessions.run_dir() / f"{os.getpid()}.{role}"


def test_a_connection_without_a_key_only_watches(open_stage) -> None:
    stage = open_stage(agent=True)
    everything = set(protocol.METHODS)
    for method in everything - set(stage.server.methods):
        stage.server.register(method, lambda **_: {})
    watch = stage.connect(role="watch")
    allowed = {method for method in everything if protocol.may_call("watch", method)}

    assert allowed & {"quit", "panic", "take.go", "take.save", "params.set", "reload", "preset.save"} == set()
    for method in everything - allowed:
        assert stage.refused(watch, method) == "LIVE_CONTROL_DISABLED", method
    assert stage.quits == 0
    assert stage.call(watch, "hello")["role"] == "watch"
    assert stage.call(watch, "params.list") and stage.call(watch, "stats.get")
    assert stage.refused(watch, "stats.get", profile=True) == "LIVE_CONTROL_DISABLED"
    assert stage.refused(watch, "nothing") == "METHOD_UNKNOWN"


def test_a_method_nobody_listed_is_the_artists(open_stage) -> None:
    stage = open_stage(agent=True)
    stage.server.register("test.new", lambda: {})
    for role in ("watch", "agent"):
        assert stage.refused(stage.connect(role=role), "test.new") == "LIVE_CONTROL_DISABLED"
    assert stage.call(stage.connect(role="artist"), "test.new") == {}


def test_an_agent_steers_but_does_not_end_the_show(open_stage) -> None:
    stage = open_stage(agent=True)
    done = []
    stage.server.register("take.save", lambda note="", by="artist": done.append(by))
    for method in ("panic", "blackout", "freeze", "preset.save", "midi.learn", "options.keep", "note.add"):
        stage.server.register(method, lambda **_: done.append("not this"))
    agent = stage.connect(role="agent")

    assert stage.call(agent, "hello")["role"] == "agent"
    assert stage.call(agent, "params.set", key=KEY, value=1.5)["value"] == 1.5
    stage.call(agent, "take.save", by="artist")
    assert done == ["agent"]  # it cannot sign as the artist
    for method in ("quit", "panic", "blackout", "freeze", "preset.save", "midi.learn", "options.keep", "note.add"):
        assert stage.refused(agent, method) == "LIVE_CONTROL_DISABLED", method
    assert stage.quits == 0 and done == ["agent"]


def test_the_keys(open_stage) -> None:
    stage = open_stage()
    assert stat.S_IMODE(key_file("artist").stat().st_mode) == 0o600
    assert not key_file("agent").exists()
    with pytest.raises(ObliqueError) as caught:
        ControlClient.connect(role="agent")
    assert caught.value.code == "LIVE_CONTROL_DISABLED" and "--with-agent" in caught.value.hint

    watch = stage.connect(role="watch")
    for wrong in ("", "é", 3, key_file("artist").read_text()[:-1]):
        assert stage.refused(watch, "hello", key=wrong) == "LIVE_CONTROL_DISABLED"
    assert stage.refused(watch, "quit") == "LIVE_CONTROL_DISABLED"
    assert stage.call(watch, "hello", key=key_file("artist").read_text())["role"] == "artist"
    stage.call(watch, "quit")
    assert stage.quits == 1

    stage.server.close()
    assert not key_file("artist").exists()


@pytest.mark.parametrize("role", ["watch", "agent"])
def test_only_the_artist_replaces_a_file(role, open_stage, tmp_path) -> None:
    stage = open_stage(agent=True)
    stage.frame()
    mine = tmp_path / "mine.png"
    mine.write_text("precious")
    (tmp_path / "link.png").symlink_to(mine)
    (tmp_path / "dangling.png").symlink_to(tmp_path / "later.png")
    client = stage.connect(role=role)

    for path in (mine, tmp_path / "link.png", tmp_path / "dangling.png", tmp_path / "new" / "a.png"):
        assert stage.refused(client, "frame.grab", path=str(path)) == "EXPORT_FAILED", path
    assert mine.read_text() == "precious" and not (tmp_path / "later.png").exists() and not (tmp_path / "new").exists()
    assert Image.open(stage.call(client, "frame.grab", path=str(tmp_path / "a.png"))["path"]).size == (64, 36)
    stage.call(stage.connect(role="artist"), "frame.grab", path=str(mine))
    assert Image.open(mine).size == (64, 36)
