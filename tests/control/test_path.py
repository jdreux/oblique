"""The light path of a running show: its methods and events, and the page's end of them."""

from __future__ import annotations

import base64
import io
import json
import queue
import sys
import tempfile
import threading
import time
from importlib.metadata import version
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from oblique.control.client import ControlClient
from oblique.control.features import path as feature
from oblique.control.protocol import MAX_LINE
from oblique.control.server import _Client
from oblique.control.show import Show
from oblique.core.errors import ObliqueError
from oblique.core.live_path import PathFrame, Sheet
from oblique.path_ui.live import Heard, LiveShow
from oblique.path_ui.remembered import recall
from oblique.testing.headless_show import HeadlessEngine
from oblique.toolkit import describe_module
from tests.control.test_studio import patch  # noqa: F401 - a fixture
from tests.inputs.test_device_recovery import Card
from tests.test_path_ui import PATCH, request, served_by


def run(patch, work, size=(64, 36)):  # noqa: F811
    """Run a show with a socket while *work* talks to it from a thread."""
    failures = []

    def talk(show):
        try:
            work(show)
        except BaseException as exc:
            failures.append(exc)
        finally:
            show.quit()

    with Show(str(patch)) as show:
        loaded = show.load(size)
        threads = []

        def begin(dt):
            if not threads:
                threads.append(threading.Thread(target=talk, args=(show,)))
                threads[0].start()

        show.on_frame(begin)
        show.run(HeadlessEngine(loaded.patch, *size, seconds=40), python=True, sound=False)
    threads[0].join(10)
    if failures:
        raise failures[0]


@pytest.fixture(autouse=True)
def run_dir(monkeypatch):
    """A folder of its own for each show. A Mac allows a socket's path 103 bytes, which pytest's folders can exceed."""
    with tempfile.TemporaryDirectory(prefix="oblique-", dir="/tmp") as folder:
        monkeypatch.setenv("OBLIQUE_RUN_DIR", folder)
        yield


def wait_for(ready):
    end = time.monotonic() + 15
    while not (value := ready()):
        assert time.monotonic() < end
        time.sleep(0.02)
    return value


def test_frames_come_while_somebody_wants_them(patch):  # noqa: F811
    def work(show):
        with ControlClient.connect(role="artist") as client:
            assert not client.call("path.get")
            assert show.runner.observer is None
            client.call("subscribe", events=["path.changed", "path.frame"])
            events = client.events(timeout=15)
            changed = next(events)
            assert changed.name == "path.changed"
            assert [step["name"] for step in changed.data["steps"]] == ["plain"]
            assert changed.data["audio"].endswith(".wav")
            frame = next(event for event in events if event.name == "path.frame" and "path" in event.data["sheets"])
            assert frame.data["version"] == changed.data["version"]
            assert frame.data["chosen"] == ["plain"] and frame.data["values"] == {"level": 0.25}
            sheet = frame.data["sheets"]["path"]
            image = Image.open(io.BytesIO(base64.b64decode(sheet["jpeg"])))
            assert image.size == tuple(sheet["cell"]) == (64, 36)
            assert client.call("path.scale", scale=0.5) == {"scale": 0.5}
            wait_for(lambda: show.runner.size == (32, 18))
            client.call("path.choose", steps=["plain"], alone=True)
            wait_for(lambda: show.runner.size == (64, 36))
            assert client.call("path.scale", scale=2) == {"scale": 2}  # full screen too is larger then
            wait_for(lambda: show.runner.size == (128, 72))
            pictures = (event.data["sheets"].get("chosen") for event in events if event.name == "path.frame")
            large = next(picture for picture in pictures if picture and picture["cell"] == [128, 72])
            assert Image.open(io.BytesIO(base64.b64decode(large["jpeg"]))).size == (128, 72)
        wait_for(lambda: show.runner.observer is None)  # the client has gone
        assert show.engine.render_scale == 1.0

    run(patch, work)


def test_a_picture_that_is_too_large_for_a_message_is_sent_smaller():
    size = (3840, 2160)
    noise = np.random.default_rng(1).integers(0, 256, (size[1], size[0], 4), np.uint8).tobytes()
    frame = PathFrame(1, 1, 0.0, ["noise"], {}, {}, 0.0, None, {"chosen": (Sheet(size, 1, [[0]]), noise)})
    chosen = feature.pack(frame)["sheets"]["chosen"]
    assert len(chosen["jpeg"]) < MAX_LINE
    assert Image.open(io.BytesIO(base64.b64decode(chosen["jpeg"]))).size == chosen["cell"] == (1920, 1080)


@pytest.mark.parametrize(("full", "most"), [((1920, 1080), 2.0), ((3840, 2160), 4096 / 3840), ((5120, 2880), 1.0)])
def test_more_than_the_full_size_ends_at_4k(full, most):
    path = feature._Path.__new__(feature._Path)
    path._show = SimpleNamespace(engine=SimpleNamespace(full_size=full))
    assert path._most() == pytest.approx(most)


def test_bad_requests_change_nothing(patch):  # noqa: F811
    def work(show):
        with ControlClient.connect(role="artist") as client:
            for method, params in (
                ("path.choose", {"steps": "plain"}),
                ("path.choose", {"steps": [1]}),
                ("path.choose", {"steps": [], "alone": 1}),
                ("path.scale", {"scale": 0.01}),
                ("path.scale", {"scale": 2.1}),
                ("path.scale", {"scale": "half"}),
            ):
                with pytest.raises(ObliqueError, match="must be|is from"):
                    client.call(method, **params)

    run(patch, work)


def test_the_page_follows_the_show_and_steers_it(tmp_path, monkeypatch):
    file = tmp_path / "patch.py"
    file.write_text(PATCH)

    def read(server, after):
        body = request(server, f"live?after={after}")[1]
        length = int.from_bytes(body[:4], "big")
        head = json.loads(body[4 : 4 + length])
        pictures = body[4 + length :]
        assert sum(sheet["bytes"] for sheet in head.get("sheets", [])) == len(pictures)
        assert not pictures or pictures[:2] == b"\xff\xd8"
        return head

    def work(show):
        with served_by(LiveShow(ControlClient.connect(role="artist"))) as server:
            frame = wait_for(lambda: (head := read(server, 0)).get("version") and head)
            path = request(server, f"path/{frame['version']}")[1]
            assert [node["title"] for node in path["nodes"]] == ["ring", "level", "finish"]
            assert path["patch"] == str(file)
            assert describe_module(module_name=f"{path['patch']}#ring").place.name == "ring"
            assert request(server, f"path/{frame['version']}/layout?width=600")[1]["boxes"]
            across = request(server, f"path/{frame['version']}/layout")[1]["boxes"]
            assert across[0]["x"] < across[1]["x"] < across[2]["x"]
            wait_for(lambda: request(server, "about")[1]["track"])
            about = request(server, "about")[1]
            assert about["scenes"] == ["one", "two"]

            assert request(server, "choose", {"steps": ["ring"]})[0].status == 200
            wait_for(lambda: read(server, 0)["chosen"] == ["ring"])
            assert 0.1 <= read(server, 0)["values"]["radius"] <= 0.3
            radius = request(server, "values")[1]["ring.radius"]
            assert radius["bound"] and not radius["set"]
            assert request(server, "set", {"key": "ring.radius", "value": 2.0})[0].status == 200
            wait_for(lambda: read(server, 0)["values"]["radius"] >= 0.2)
            assert request(server, "values")[1]["ring.radius"] == {**radius, "value": 2.0, "set": True}
            assert request(server, "reset", {"keys": ["ring.radius"]})[0].status == 200
            assert request(server, "values")[1]["ring.radius"] == radius
            assert request(server, "widen", {"key": "ring.radius", "to": 4})[1]["max"] == 4
            request(server, "set", {"key": "ring.radius", "value": 3.0})
            assert request(server, "values")[1]["ring.radius"] == {**radius, "value": 3.0, "max": 4.0, "set": True}
            request(server, "reset", {"keys": ["ring.radius"]})
            assert request(server, "values")[1]["ring.radius"] == radius
            assert about["panel"] is None
            assert request(server, "panel", {"width": 560.4})[0].status == 200
            assert request(server, "about")[1]["panel"] == 560
            assert request(server, "panel", {"width": "wide"})[0].status == 409
            assert request(server, "panel", {"width": None})[0].status == 200
            assert request(server, "about")[1]["panel"] is None
            assert request(server, "scale", {"scale": 0.5})[0].status == 200
            assert request(server, "scale", {"scale": 9})[0].status == 409
            assert (recall("scale"), recall("panel")) == (0.5, None)
            assert request(server, "set", {"key": "ring.none", "value": 1})[0].status == 409
            assert request(server, "set", {"key": "ring.radius"})[0].status == 400
            inputs = read(server, 0)["inputs"]
            assert "kick" in inputs["features"] and len(inputs["sound"]["bands"]) == 32
            assert inputs["controls"] == [] and inputs["gear"] is None and inputs["machines"] == []
            sounds = read(server, 0)["sounds"]
            with monkeypatch.context() as plugged:
                plugged.setitem(sys.modules, "sounddevice", Card(True, "Elektron Syntakt", 20))
                assert request(server, "machine", {"name": "syntakt"})[1] == {"machine": "syntakt"}
                wait_for(lambda: [one["state"] for one in read(server, 0)["inputs"]["machines"]] == ["ok"])
                wait_for(lambda: read(server, 0)["sounds"] == sounds + 1)
                assert read(server, 0)["status"]["plugged_in"]["used"] == "syntakt"
                assert request(server, "about")[1]["track"]["live"]
                assert request(server, "machine", {"name": "opsix"})[0].status == 409
                assert request(server, "machine", {})[0].status == 400
                assert request(server, "machine", {"name": None})[1] == {"machine": None}
                wait_for(lambda: read(server, 0)["sounds"] == sounds + 2)

            assert request(server, "presets")[1] == []
            assert request(server, "save", {"name": "warm"})[0].status == 200
            assert request(server, "presets")[1] == ["warm"]
            request(server, "set", {"key": "ring.glow", "value": 0.9})
            answer, loaded = request(server, "load", {"name": "warm", "morph_s": 0})
            assert answer.status == 200 and loaded["unknown"] == []
            assert request(server, "values")[1]["ring.glow"]["value"] != 0.9
            assert request(server, "load", {"name": "none", "morph_s": 0})[0].status == 409
            assert request(server, "save", {"name": "../warm"})[0].status == 409
            assert request(server, "blackout", {})[0].status == 200
            wait_for(lambda: read(server, 0)["status"]["blackout"])
            assert request(server, "learn", {"key": "ring.glow"})[0].status == 200
            wait_for(lambda: read(server, 0)["status"]["midi"]["learning"] == {"key": "ring.glow"})
            assert request(server, "cancel", {})[0].status == 200
            wait_for(lambda: read(server, 0)["status"]["midi"]["learning"] is None)
            assert request(server, "unmap", {"action": "blackout"})[0].status == 200
            assert request(server, "learn", {})[0].status == 409
            settings = request(server, "settings")[1]
            assert settings["midi"]["wanted"] == "none" and settings["midi"]["mappings"] == []
            assert settings["version"].startswith(version("oblique"))
            assert request(server, "listen", {"wanted": ""})[0].status == 409
            assert recall("midi") is None
            assert request(server, "listen", {"wanted": "Knobs"})[1]["wanted"] == "Knobs"
            assert recall("midi") == "Knobs"

            assert request(server, "seek", {"t": 5.0})[0].status == 200
            wait_for(lambda: read(server, 0)["t"] >= 5.0)
            assert request(server, "pause", {"on": "yes"})[0].status == 409
            assert request(server, "pause", {"on": True})[1] == {"paused": True}
            wait_for(lambda: read(server, 0)["status"]["paused"])
            held = wait_for(lambda: read(server, 0)["t"])
            time.sleep(0.2)
            assert read(server, 0)["t"] == held == show.runner.last.frame.t
            number = read(server, 0)["number"]
            request(server, "set", {"key": "ring.glow", "value": 0.7})
            request(server, "load", {"name": "warm", "morph_s": 4})  # without time to morph in, it is there at once
            drawn = wait_for(lambda: (new := read(server, 0))["number"] > number and new)
            assert drawn["t"] == held
            assert request(server, "values")[1]["ring.glow"]["value"] != 0.7
            assert request(server, "pause", {"on": False})[1] == {"paused": False}
            wait_for(lambda: read(server, 0)["t"] > held)
            assert request(server, "scene", {"name": "two"})[0].status == 200
            wait_for(lambda: read(server, 0)["version"] != frame["version"])
            assert request(server, "scene", {"name": "none"})[0].status == 409
            assert request(server, "choose", {})[0].status == 400
            assert request(server, "path", {"t": 1})[0].status == 404
            assert request(server, "seek", {"t": 1.0}, headers={"Origin": "https://evil.example"})[0].status == 403
            assert request(server, "live", secret="wrong")[0].status == 403

            file.write_text(PATCH.replace("features.kick)", "features.kik)"))
            wait_for(lambda: read(server, 0)["status"]["error"])
            show.quit()
            wait_for(lambda: read(server, 0)["ended"])

    run(file, work)


def test_only_the_newest_frame_waits_for_a_client():
    client = _Client(None)
    for number, name in enumerate(["path.frame", "status", "path.frame", "log", "path.frame"]):
        client.put(name, str(number).encode())
    assert list(client.queue) == [("status", b"1"), ("log", b"3"), ("path.frame", b"4")]


def test_pictures_that_are_too_much_for_a_message_are_packed_harder(monkeypatch):
    qualities = []
    monkeypatch.setattr(feature, "_jpeg", lambda sheet, pixels, quality: qualities.append(quality) or "x" * 10**6)
    frame = feature.PathFrame(1, 2, 3.0, ["a"], {}, {}, 3.0, None, {"path": (feature.Sheet((1, 1), 1, [[0]]), b"")})
    assert feature.pack(frame)["sheets"] == {}
    assert qualities == list(feature._QUALITIES)


def test_a_page_that_sees_every_second_frame_gets_every_picture():
    """The small pictures come with every second frame. A page at half the rate may see only the others."""
    both, chosen = {"path": b"small", "chosen": b"large"}, {"chosen": b"large"}

    def frame(sheets, version=1):
        packed = {
            name: {"cell": [1, 1], "columns": 1, "jpeg": base64.b64encode(jpeg).decode()}
            for name, jpeg in sheets.items()
        }
        return SimpleNamespace(name="path.frame", data={"version": version, "chosen": ["ring"], "sheets": packed})

    class Client:
        closed = False

        def __init__(self):
            self.frames = queue.Queue()

        def call(self, method, **params):
            return {"patch": "patch"} if method == "hello" else None

        def events(self):
            return iter(self.frames.get, None)

    def names(after):
        body = show.newest(after)
        length = int.from_bytes(body[:4], "big")
        head = json.loads(body[4 : 4 + length])
        return head["number"], {sheet["name"] for sheet in head.get("sheets", [])}

    client = Client()
    show = LiveShow(client)
    after = 0
    for _ in range(3):
        client.frames.put(frame(both))
        client.frames.put(frame(chosen))
        wait_for(lambda: show._number == after + 2)
        assert names(after) == (after + 2, {"path", "chosen"})
        after += 2
    client.frames.put(frame(chosen))
    assert names(after) == (after + 1, {"chosen"})  # what the page has is not sent again
    client.frames.put(frame(both))
    client.frames.put(frame(chosen, version=2))
    wait_for(lambda: show._number == after + 3)
    assert names(after) == (after + 3, {"chosen"})  # and none of another path
    client.frames.put(None)
    show.wait()


def test_live_sound_leaves_a_record():
    heard = Heard()
    assert heard.track()["levels"] == []
    for t, level in ((0.0, 0.1), (0.1, 0.2), (0.25, 0.1), (0.9, 0.4)):
        heard.add(t, level)
    # the loudest of each fifth of a second, held where no frame came
    assert heard.track()["levels"] == [0.5, 0.25, 0.25, 0.25, 1.0]
    for step in range(5, 2000):
        heard.add((step + 0.5) / 5, 0.001)
    track = heard.track()
    assert len(track["levels"]) * track["step"] == track["duration"]  # what is older goes
    assert max(track["levels"]) < 0.1  # hiss stays low
    heard.add(0.0, 0.1)  # the show began again
    assert heard.track()["levels"] == [1.0]


def test_a_long_gap_in_live_sound_is_filled_once():
    heard = Heard()
    heard.add(0.0, 0.1)
    heard.add(10_000.0, 0.1)
    assert len(heard.track()["levels"]) == 600
