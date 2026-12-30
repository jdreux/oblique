"""What ``start`` and ``live`` share, ``oblique ctl``, and finding a show in another process."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from oblique import cli
from oblique.control import sessions
from oblique.control.client import ControlClient
from oblique.control.ctl import read_arguments
from oblique.control.show import Show
from oblique.core import live_api, logger
from oblique.core.errors import ExitCode, ObliqueError
from oblique.core.param_store import active_store
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]
CHAIN = str(ROOT / "tests/reference_patches/ref_chain.py")
SLIDER = """from oblique import ObliquePatch
from oblique.core.live_api import chart, midi_map, slider
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams

def oblique_patch(width, height):
    speed = slider("speed", max=4.0, default=1.0, group="mine")
    midi_map(20, "mine.speed")
    cube = RotatingCube(RotatingCubeParams(width=width, height=height, speed=speed.bind("mine.speed")))
    def tick(t):
        chart("speed", speed.get("mine.speed"))
        return cube
    return ObliquePatch(tick_callback=tick)
"""


def run(show: Show, frames: int, **options) -> None:
    create_gpu_context().release()
    loaded = show.load((32, 18))
    drawn = []
    show.on_frame(lambda dt: drawn.append(dt) or (len(drawn) > frames and show.quit()))
    show.run(HeadlessEngine(loaded.patch, 32, 18, paced=False), sound=False, **options)


def test_hooks_run_before_each_frame_and_a_failing_one_does_not_stop_the_show() -> None:
    seen: list[float] = []
    closed: list[str] = []
    messages: list[str] = []

    def fails(dt: float) -> None:
        raise RuntimeError("the cable is out")

    logger.add_log_sink(lambda level, text: messages.append(text) if level == "ERROR" else None)
    try:
        with Show(CHAIN, control=False) as show:
            show.on_frame(fails)
            show.on_frame(seen.append)
            show.on_close(lambda: closed.append("closed"))
            run(show, frames=5)
            assert active_store() is show.store
    finally:
        logger._log_sinks.clear()

    assert len(seen) == 6 and seen[0] == 0.0 and all(0 < dt <= 0.1 for dt in seen[1:])
    assert closed == ["closed"]
    assert len([text for text in messages if "the cable is out" in text]) == 1
    assert active_store() is None and live_api._slider_fn is None


def test_sliders_charts_and_midi_maps_of_the_patch_work(tmp_path) -> None:
    (tmp_path / "patch.py").write_text(SLIDER)
    with Show(str(tmp_path / "patch.py")) as show:
        published = []
        show.on_frame(lambda dt: setattr(show.server, "publish", lambda name, data=None: published.append(name)))
        run(show, frames=3)
        assert "mine.speed" in show.store and show.midi.mappings == {20: "mine.speed"}
        assert "chart" in published


def test_a_show_goes_on_without_its_socket(tmp_path, monkeypatch) -> None:
    (tmp_path / "file").touch()
    monkeypatch.setenv("OBLIQUE_RUN_DIR", str(tmp_path / "file" / "run"))
    methods = []
    with Show(CHAIN) as show:
        show.on_frame(lambda dt: methods.append(len(show.server.methods)))
        run(show, frames=2)
    assert methods and methods[0] >= 8


@pytest.fixture
def running_show():
    command = [sys.executable, "-m", "oblique.testing.headless_show", CHAIN, "--size", "64x36", "--seconds", "120"]
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL)
    try:
        yield process
    finally:
        process.kill()
        process.wait()


def ctl(capsys, *arguments: str) -> dict:
    status = cli.main(["ctl", *arguments, "--json"])
    printed = json.loads(capsys.readouterr().out)
    assert (status == 0) is printed["ok"]
    return printed["result"] if printed["ok"] else {**printed["error"], "status": status}


def test_ctl_steers_a_show_in_another_process(running_show, capsys, tmp_path, monkeypatch) -> None:
    pid = running_show.pid
    assert sessions.wait_for_session(running_show).pid == pid

    assert [session["pid"] for session in ctl(capsys, "--list")["sessions"]] == [pid]
    assert ctl(capsys, "hello")["patch"] == CHAIN
    assert ctl(capsys, "params.set", "key=level.contrast", "value=1.5", "--session", str(pid))["value"] == 1.5
    values = {entry["key"]: entry["value"] for entry in ctl(capsys, "params.list")}
    assert values["level.contrast"] == 1.5
    monkeypatch.chdir(tmp_path)
    assert ctl(capsys, "frame.grab", "path=now.png")["path"] == str(tmp_path / "now.png")
    assert (tmp_path / "now.png").is_file()
    assert ctl(capsys, "params.set", "key=nope", "value=1")["status"] == ExitCode.USAGE
    assert ctl(capsys, "hello", "--session", "1")["code"] == "SESSION_NOT_FOUND"
    assert ctl(capsys, "stats.get", "--as", "watch")["telemetry"]
    for role in ("watch", "agent"):  # the show was not opened to an agent
        assert ctl(capsys, "quit", "--as", role)["code"] == "LIVE_CONTROL_DISABLED"

    follower = subprocess.Popen(
        [sys.executable, "-m", "oblique.cli", "ctl", "subscribe", "events=status,telemetry", "--json"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert json.loads(follower.stdout.readline())["event"] == "status"
    assert json.loads(follower.stdout.readline())["event"] == "telemetry"

    assert cli.main(["ctl", "quit"]) == 0
    assert capsys.readouterr().out == "ok\n"
    assert running_show.wait(timeout=20) == 0
    follower.stdout.read()
    assert follower.wait(timeout=20) == 0  # it ends with the show
    assert not any(path.exists() for path in sessions.session_files(pid))
    assert cli.main(["ctl", "--list"]) == 0
    assert capsys.readouterr().out == "No show is running.\n"


@pytest.mark.parametrize(
    "broken",
    ["def oblique_patch(width, height)\n", "import sys\nsys.exit(3)\n", "raise RuntimeError('no')\n"],
    ids=["syntax", "exit", "raises"],
)
def test_a_failed_reload_by_an_agent_keeps_the_show_and_its_roles(tmp_path, broken) -> None:
    patch = tmp_path / "patch.py"
    good = Path(CHAIN).read_text()
    patch.write_text(good)
    command = [sys.executable, "-m", "oblique.testing.headless_show", str(patch), "--size", "64x36", "--with-agent"]
    process = subprocess.Popen([*command, "--seconds", "120"], cwd=ROOT, stdout=subprocess.DEVNULL)

    def reload(client: ControlClient, text: str, outcome: str) -> None:
        patch.write_text(text)
        client.call("reload")
        for event in client.events(timeout=20):
            if event.data.get("reload", {}).get("state") == outcome:
                return
        raise AssertionError(f"the reload was never '{outcome}'")

    try:
        pid = sessions.wait_for_session(process).pid
        with ControlClient.connect(pid, role="agent") as agent, ControlClient.connect(pid, role="artist") as artist:
            agent.call("params.set", key="level.contrast", value=1.5)
            agent.call("subscribe", events=["status"])
            reload(agent, broken, "failed")

            values = {entry["key"]: entry["value"] for entry in agent.call("params.list")}
            assert values["level.contrast"] == 1.5
            drawn = agent.call("frame.grab")["t"]
            time.sleep(0.2)
            assert agent.call("frame.grab")["t"] > drawn  # the old patch goes on
            with pytest.raises(ObliqueError, match="may not call quit"):
                agent.call("quit")
            artist.call("blackout")

            reload(agent, good, "ok")
            with pytest.raises(ObliqueError, match="may not call quit"):
                agent.call("quit")
            artist.call("quit")
        assert process.wait(timeout=20) == 0
    finally:
        process.kill()
        process.wait()


def test_the_files_of_a_dead_process_are_cleaned_up(running_show, capsys) -> None:
    pid = sessions.wait_for_session(running_show).pid
    client = ControlClient.connect(pid)
    os.kill(pid, signal.SIGKILL)
    assert list(client.events(timeout=10)) == [] and client.closed
    assert ctl(capsys, "--list") == {"sessions": []}  # not reaped yet, so its files stay and it is not listed
    running_show.wait()
    files = sessions.session_files(pid)
    assert all(path.exists() for path in files)

    with Show(CHAIN) as show:  # a new show cleans up
        seen = []
        show.on_frame(lambda dt: seen.append((all(path.exists() for path in files), len(sessions.live_sessions()))))
        run(show, frames=1)
    assert seen[0] == (False, 1)


def test_wait_for_session_tells_when_the_process_has_ended() -> None:
    process = subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"])
    with pytest.raises(ObliqueError, match="status 3"):
        sessions.wait_for_session(process)


def test_latest_is_the_one_started_last(monkeypatch) -> None:
    monkeypatch.setattr(sessions, "_answers", lambda session: True)
    pids = [os.getpid(), os.getppid()]
    try:
        for age, pid in enumerate(pids):
            sessions.make_run_dir()
            sessions.write_session(sessions.Session(pid, "p", time.time() - age, "/nowhere", 1))
        assert [session.pid for session in sessions.live_sessions()] == pids
        assert sessions.find_session("latest").pid == sessions.find_session().pid == pids[0]
        assert sessions.find_session(str(pids[1])).pid == pids[1]
    finally:
        for pid in pids:
            sessions.remove_session(pid)


def test_ctl_arguments() -> None:
    arguments = ["value=0.5", "name=drop", "on=true", "text=a=b", "events=[1]", 'quoted="1"']
    assert read_arguments(arguments) == {
        "value": 0.5,
        "name": "drop",
        "on": True,
        "text": "a=b",
        "events": [1],
        "quoted": "1",
    }
    with pytest.raises(ObliqueError):
        read_arguments(["value"])


def test_ctl_without_a_method(capsys) -> None:
    assert ctl(capsys)["code"] == "USAGE_ERROR"


@pytest.mark.parametrize("command", ["start", "live"])
def test_no_control(command, capsys, monkeypatch) -> None:
    from oblique import live

    assert cli.main([command, CHAIN, "--no-control", "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["control"] is False
    assert cli.main([command, CHAIN, "--no-control", "--dry-run"]) == 0
    assert "Control socket: disabled" in capsys.readouterr().out
    if command == "live":
        seen: list[list[str]] = []
        monkeypatch.setattr(live, "main", lambda: seen.append(sys.argv))
        assert cli.main(["live", CHAIN, "--no-control"]) == 0
        assert "--no-control" in seen[0]


def test_a_lost_display_reaches_the_status(tmp_path) -> None:
    from types import SimpleNamespace

    show = Show("unused", control=False)
    engine = SimpleNamespace(run=lambda before_frame, after_frame: None)
    show.run(engine)
    statuses = {}
    show.server = SimpleNamespace(set_status=statuses.__setitem__, close=lambda: None)
    engine.on_status({"display": "lost", "monitor": "screen", "fullscreen": False})
    show.server = None
    assert statuses == {"display": {"display": "lost", "monitor": "screen", "fullscreen": False}}
