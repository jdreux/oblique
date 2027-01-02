"""The ``live_*`` tools: the MCP server against a running show."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from oblique.control import sessions
from oblique.control.client import ControlClient
from oblique.control.server import ControlServer
from oblique.core.errors import ObliqueError
from oblique.core.param_store import ParamStore
from oblique.toolkit import running
from oblique.toolkit.registry import all_tools
from tests.toolkit.test_mcp import pictures, require_gpu, serve  # noqa: F401  (a fixture)
from tests.toolkit.test_toolkit_tools import ROOT

ALLOW = ("--allow-live-control",)
SHADER = """#version 330 core
uniform float u_level;
out vec4 color;
void main() { color = vec4(u_level, 0, 0, 1); }
"""
PATCH = """\
from pathlib import Path
from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core.live_api import slider

class Plain(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("plain.frag"))
    def prepare_uniforms(self, t):
        return {"u_level": self.level.get("mine.level")}

def oblique_patch(width, height):
    module = Plain(BaseAVParams(width=width, height=height))
    module.level = slider("level", default=0.25, group="mine")
    return ObliquePatch(tick_callback=lambda t: module)
"""
KEY = "mine.level"
# One call of every write tool.
WRITES = {
    "live_set_param": {"key": KEY, "value": 1.0},
    "live_reload": {},
    "live_scene_go": {"name": "drop"},
    "live_preset_load": {"name": "warm"},
    "live_start": {"patch": "patch.py"},
    "live_stop": {},
    "live_offer": {"options": [f"bright: {KEY}=1.0"]},
    "live_reset_params": {"keys": [KEY]},
    "live_take_go": {"number": 1},
    "live_take_save": {},
    "live_loop": {"start": 1.0, "end": 2.0},
}
READS = ("live_get_params", "live_grab_frame", "live_stats", "live_machines", "live_watch", "live_feedback")


@pytest.fixture
def workdir(tmp_path, monkeypatch) -> Iterator[Path]:
    """A working directory with a patch, and a folder of its own for the running shows."""
    run = tempfile.mkdtemp(prefix="obl")  # a socket path may hold about 100 bytes, less than tmp_path
    monkeypatch.setenv("OBLIQUE_RUN_DIR", run)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "plain.frag").write_text(SHADER)
    (tmp_path / "patch.py").write_text(PATCH)
    try:
        yield tmp_path
    finally:
        for left in sessions.live_sessions():  # a failed test leaves no show behind
            if left.pid != os.getpid():
                os.kill(left.pid, 9)
        shutil.rmtree(run, ignore_errors=True)


@pytest.fixture
def show(require_gpu, workdir) -> Iterator[str]:  # noqa: F811
    """The handle of a headless show of the patch, started by someone else than the server."""
    command = [sys.executable, "-m", "oblique.testing.headless_show", "patch.py", "--size", "64x36"]
    process = subprocess.Popen([*command, "--seconds", "300"], stdout=subprocess.DEVNULL)
    try:
        yield str(sessions.wait_for_session(process, 60).pid)
    finally:
        process.kill()
        process.wait()


def red(result) -> float:
    assert not result.is_error, result.content[0].text
    (picture,) = pictures(result)
    return float(np.asarray(picture.convert("RGB"))[..., 0].mean()) / 255


def text(result) -> str:
    return result.content[0].text


def test_the_live_tools_are_listed_and_have_no_command() -> None:
    tools = {spec.name: spec for spec in all_tools() if spec.name.startswith("live_")}

    assert set(tools) == {"live_sessions", *READS, *WRITES}
    assert all(spec.mcp and spec.cli is None for spec in tools.values())


def test_with_the_flag_a_set_value_shows_in_the_picture(show, workdir) -> None:
    async def script(client):
        async def call(name: str, **arguments):
            return await client.call_tool(name, {"session": show, **arguments} if name != "live_sessions" else {})

        results = {"listed": await call("live_sessions"), "params": await call("live_get_params")}
        results["before"] = await call("live_grab_frame")
        results["set"] = await call("live_set_param", key=KEY, value=1.0)
        results["after"] = await call("live_grab_frame", max_width=32)
        results["stats"] = await call("live_stats")
        results["unknown"] = await call("live_set_param", key="mine.nothing", value=1.0)
        (workdir / "plain.frag").write_text(SHADER.replace("u_level, 0", "0.75, 0"))
        results["reload"] = await call("live_reload")
        results["reloaded"] = await call("live_grab_frame")
        (workdir / "patch.py").write_text("def oblique_patch(:\n")
        results["broken"] = await call("live_reload")
        results["kept"] = await call("live_grab_frame")
        return results

    results = serve(workdir, script, flags=ALLOW)

    (listed,) = results["listed"].structured_content["sessions"]
    assert (listed["session"], listed["patch"], listed["started_by_this_server"]) == (show, "patch.py", False)
    assert [entry["key"] for entry in results["params"].structured_content["params"]] == ["master.level", KEY]
    assert red(results["before"]) == pytest.approx(0.25, abs=0.01)
    assert results["set"].structured_content["result"] == {"key": KEY, "value": 1.0}
    assert red(results["after"]) == pytest.approx(1.0, abs=0.01)
    assert results["after"].structured_content["width"] == 32
    assert results["stats"].structured_content["stats"]["telemetry"]["frame"] > 0
    assert results["unknown"].is_error and text(results["unknown"]).startswith("PARAM_UNKNOWN: ")
    assert results["reload"].structured_content["state"] == "ok", results["reload"].structured_content
    assert red(results["reloaded"]) == pytest.approx(0.75, abs=0.01)
    broken = results["broken"].structured_content
    assert broken["state"] == "failed" and broken["errors"][0]["code"] == "PATCH_IMPORT_FAILED"
    assert red(results["kept"]) == pytest.approx(0.75, abs=0.01)


def test_without_the_flag_the_show_can_be_watched_and_not_changed(show, workdir) -> None:
    async def script(client):
        writes = {}
        for name, arguments in WRITES.items():
            handle = {} if name == "live_start" else {"session": show}
            writes[name] = await client.call_tool(name, {**handle, **arguments})
        reads = {name: await client.call_tool(name, {"session": show}) for name in READS}
        reads["live_sessions"] = await client.call_tool("live_sessions", {})
        return writes, reads

    writes, reads = serve(workdir, script)

    for name, result in writes.items():
        assert result.is_error and result.structured_content["code"] == "LIVE_CONTROL_DISABLED", name
    for name, result in reads.items():
        assert not result.is_error, f"{name}: {text(result)}"
    assert red(reads["live_grab_frame"]) == pytest.approx(0.25, abs=0.01)
    assert [found.pid for found in sessions.live_sessions()] == [int(show)]  # nothing was started or stopped


@pytest.fixture
def open_show(require_gpu, workdir) -> Iterator[str]:  # noqa: F811
    """A show that the artist opened to an agent."""
    command = [sys.executable, "-m", "oblique.testing.headless_show", "patch.py", "--size", "64x36", "--with-agent"]
    process = subprocess.Popen([*command, "--seconds", "300"], stdout=subprocess.DEVNULL)
    try:
        yield str(sessions.wait_for_session(process, 60).pid)
    finally:
        process.kill()
        process.wait()


def test_building_together_on_a_show_that_is_open_to_an_agent(open_show, workdir) -> None:
    async def script(client):
        async def call(name: str, **arguments):
            result = await client.call_tool(name, {"session": open_show, **arguments})
            assert not result.is_error, f"{name}: {text(result)}"
            return result

        assert (await client.call_tool("live_start", {"patch": "patch.py"})).is_error  # that is another matter
        await call("live_offer", options=[f"bright: {KEY}=1.0"], question="How bright?")
        no_patch = await client.call_tool("live_offer", {"session": open_show, "options": ["other: other.py"]})
        assert no_patch.is_error

        def artist() -> None:
            time.sleep(0.5)
            with ControlClient.connect(int(open_show), role="artist") as panel:
                panel.call("options.show", step=1)
                panel.call("note.add", text="too much")
                panel.call("options.drop")
                panel.call("params.set", key=KEY, value=0.5)

        said = threading.Thread(target=artist)
        said.start()
        heard = await call("live_feedback", wait_s=30)
        said.join()
        rest = await call("live_feedback", since=heard.structured_content["last"], wait_s=0.2)
        everything = await call("live_feedback")
        watched = await call("live_watch", seconds=0.3, frames=3)
        await call("live_take_save", note="half")
        await call("live_reset_params", keys=[KEY])
        back = await call("live_take_go", number=1)
        await call("live_loop", start=1.0, end=2.0)
        looped = (await call("live_feedback", since=10**6)).structured_content["state"]["loop"]
        await call("live_loop")
        return heard, rest, everything, watched, back, looped

    heard, rest, everything, watched, back, looped = serve(workdir, script)

    first = heard.structured_content["entries"][0]
    assert (first["kind"], first["text"], first["values"]) == ("note", "too much", {KEY: 1.0})
    assert red(heard) == pytest.approx(1.0, abs=0.01)  # the picture of the note
    assert first not in rest.structured_content["entries"]
    assert [entry["kind"] for entry in everything.structured_content["entries"]] == ["note", "dropped"]
    assert everything.structured_content["values"] == [{"key": KEY, "value": 0.5, "file": 0.25, "multiplies": False}]
    assert len(watched.structured_content["times"]) == 3 and len(pictures(watched)) == 1
    assert back.structured_content["result"]["saved"] == 2
    assert looped == {"start": 1.0, "end": 2.0}


def test_bad_handles_and_shows_of_others(show, workdir) -> None:
    bad = ("999999999", "latest", "", "the show")
    named = [name for name in (*READS, *WRITES) if name != "live_start"]

    async def script(client):
        wrong = []
        for handle in bad:
            for name in named:
                arguments = {**WRITES.get(name, {}), "session": handle}
                wrong.append((name, handle, await client.call_tool(name, arguments)))
        missing = await client.call_tool("live_get_params", {})
        refused = await client.call_tool("live_stop", {"session": show})
        alive = await client.call_tool("live_stats", {"session": show})
        return wrong, missing, refused, alive

    wrong, missing, refused, alive = serve(workdir, script, flags=ALLOW)

    for name, handle, result in wrong:
        assert result.is_error and result.structured_content["code"] == "SESSION_NOT_FOUND", (name, handle)
    assert missing.is_error and missing.structured_content["code"] == "USAGE_ERROR"
    assert refused.is_error and refused.structured_content["code"] == "SESSION_NOT_OWNED"
    assert not alive.is_error


@pytest.fixture
def stand_in(workdir) -> Iterator[tuple[ControlServer, str]]:
    """A control server with no show behind it, and no feature but what a test registers."""

    class Runner:
        last = source = playback = hold = None

    server = ControlServer(Runner(), ParamStore(), patch="stand-in")
    stop = threading.Event()

    def pump() -> None:
        while not stop.wait(0.002):
            server.pump()

    server._telemetry = dict  # there are no frames to report
    thread = threading.Thread(target=pump, daemon=True)
    thread.start()
    try:
        yield server, str(os.getpid())
    finally:
        stop.set()
        thread.join()
        server.close()


def test_scenes_and_presets_are_passed_on(stand_in, monkeypatch) -> None:
    server, handle = stand_in
    monkeypatch.setattr(running, "_control_allowed", True)
    with pytest.raises(ObliqueError) as caught:
        running.live_scene_go(session=handle, name="drop")
    assert caught.value.code == "METHOD_NOT_AVAILABLE"

    calls = []
    server.register("scene.go", lambda name, fade_s=1.0: calls.append((name, fade_s)))
    server.register("preset.load", lambda name, morph_s=0.0: {"unknown": [name, morph_s]})
    running.live_scene_go(session=handle, name="drop")
    running.live_scene_go(session=handle, name="calm", fade_s=4.0)
    loaded = running.live_preset_load(session=handle, name="warm", morph_s=2.0)

    assert calls == [("drop", 1.0), ("calm", 4.0)]
    assert loaded.result == {"unknown": ["warm", 2.0]}


@pytest.fixture
def display(monkeypatch) -> Iterator[None]:
    """A display for a window: the one there is, or a virtual one."""
    if os.environ.get("DISPLAY") or sys.platform == "darwin":
        yield
        return
    if shutil.which("Xvfb") is None:
        assert not os.environ.get("OBLIQUE_REQUIRE_GPU"), "install xvfb to test windows"
        pytest.skip("no display and no Xvfb")
    read, write = os.pipe()
    server = subprocess.Popen(["Xvfb", "-displayfd", str(write)], pass_fds=[write], stderr=subprocess.DEVNULL)
    os.close(write)
    try:
        with os.fdopen(read) as number:
            monkeypatch.setenv("DISPLAY", f":{number.readline().strip()}")
        yield
    finally:
        server.terminate()
        server.wait()


def test_a_started_show_runs_until_it_is_stopped(require_gpu, display, workdir) -> None:  # noqa: F811
    async def script(client):
        started = await client.call_tool("live_start", {"patch": "patch.py", "width": 64, "height": 36})
        assert not started.is_error, text(started)
        handle = {"session": started.structured_content["session"]}
        results = {"started": started, "listed": await client.call_tool("live_sessions", {})}
        results["set"] = await client.call_tool("live_set_param", {**handle, "key": KEY, "value": 0.5})
        results["frame"] = await client.call_tool("live_grab_frame", handle)
        results["stop"] = await client.call_tool("live_stop", handle)
        results["again"] = await client.call_tool("live_stop", handle)
        results["missing"] = await client.call_tool("live_start", {"patch": "nothing.py"})
        results["option"] = await client.call_tool("live_start", {"patch": "--help"})
        return results

    results = serve(workdir, script, flags=ALLOW)

    (listed,) = results["listed"].structured_content["sessions"]
    assert listed["session"] == results["started"].structured_content["session"]
    assert listed["started_by_this_server"] is True
    assert "Control socket open" in Path(results["started"].structured_content["log"]).read_text()
    assert red(results["frame"]) == pytest.approx(0.5, abs=0.01)
    stopped = results["stop"].structured_content
    assert (stopped["exit_status"], stopped["forced"]) == (0, False)
    assert results["again"].structured_content["code"] == "SESSION_NOT_FOUND"
    assert results["missing"].structured_content["code"] == "PATCH_NOT_FOUND", text(results["missing"])
    assert results["option"].structured_content["code"] == "USAGE_ERROR"
    assert sessions.live_sessions() == []


def test_a_show_that_outlives_its_server_stays(require_gpu, display, workdir) -> None:  # noqa: F811
    async def script(client):
        started = await client.call_tool("live_start", {"patch": "patch.py", "width": 64, "height": 36})
        assert not started.is_error, text(started)
        return int(started.structured_content["session"])

    pid = serve(workdir, script, flags=ALLOW)
    time.sleep(0.5)

    assert [found.pid for found in sessions.live_sessions()] == [pid]
    with ControlClient.connect(pid, role="artist") as left:
        left.call("quit")
