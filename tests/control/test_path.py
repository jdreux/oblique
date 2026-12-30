"""The light path of a running show: its methods and events, and the page's end of them."""

from __future__ import annotations

import base64
import io
import json
import threading
import time

import pytest
from PIL import Image

from oblique.control.client import ControlClient
from oblique.control.features import path as feature
from oblique.control.server import _Client
from oblique.control.show import Show
from oblique.core.errors import ObliqueError
from oblique.path_ui.live import LiveShow
from oblique.testing.headless_show import HeadlessEngine
from tests.control.test_studio import patch  # noqa: F401 - a fixture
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
def run_dir(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("OBLIQUE_RUN_DIR", str(tmp_path_factory.mktemp("run")))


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
        wait_for(lambda: show.runner.observer is None)  # the client has gone
        assert show.engine.render_scale == 1.0

    run(patch, work)


def test_bad_requests_change_nothing(patch):  # noqa: F811
    def work(show):
        with ControlClient.connect(role="artist") as client:
            for method, params in (
                ("path.choose", {"steps": "plain"}),
                ("path.choose", {"steps": [1]}),
                ("path.choose", {"steps": [], "alone": 1}),
                ("path.scale", {"scale": 0.01}),
                ("path.scale", {"scale": "half"}),
            ):
                with pytest.raises(ObliqueError, match="must be|is from"):
                    client.call(method, **params)

    run(patch, work)


def test_the_page_follows_the_show_and_steers_it(tmp_path):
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
            moment = request(server, f"moment/{frame['version']}")[1]
            assert [node["title"] for node in moment["nodes"]] == ["ring", "level", "finish"]
            assert request(server, f"moment/{frame['version']}/layout?width=600")[1]["boxes"]
            wait_for(lambda: request(server, "about")[1]["track"])
            about = request(server, "about")[1]
            assert about["live"] and about["scenes"] == ["one", "two"]

            assert request(server, "choose", {"steps": ["ring"]})[0].status == 200
            wait_for(lambda: read(server, 0)["chosen"] == ["ring"])
            assert 0.1 <= read(server, 0)["values"]["radius"] <= 0.3
            inputs = read(server, 0)["inputs"]
            assert "kick" in inputs["features"] and len(inputs["sound"]["bands"]) == 32
            assert inputs["controls"] == [] and inputs["gear"] is None
            assert request(server, "seek", {"t": 5.0})[0].status == 200
            wait_for(lambda: read(server, 0)["t"] >= 5.0)
            assert request(server, "scene", {"name": "two"})[0].status == 200
            wait_for(lambda: read(server, 0)["version"] != frame["version"])
            assert request(server, "scene", {"name": "none"})[0].status == 409
            assert request(server, "choose", {})[0].status == 400
            assert request(server, "moment", {"t": 1})[0].status == 404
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
