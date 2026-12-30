"""``oblique path``: what the page is served, that nobody else is served, and that a moment is drawn on demand."""

import json
import threading
import time
from contextlib import contextmanager
from http.client import HTTPConnection

import pytest

from oblique.cli import build_parser, main
from oblique.path_ui import server as server_module
from oblique.path_ui.moments import Moments
from oblique.path_ui.server import STATIC, PathServer
from tests.conftest import create_gpu_context

PATCH = """\
from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width, height):
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    features = AudioFeatures(audio)
    size = {"width": width, "height": height}
    ring = ShapesModule(ShapesParams(**size, name="ring", radius=lambda: 0.1 + 0.2 * features.kick))
    return ObliquePatch(
        audio_output=audio,
        scenes={"one": ring.to(LevelModule, name="level").finish(), "two": ring.finish()},
    )
"""


@pytest.fixture
def served(tmp_path):
    """The page of a patch, without its drawing thread running."""
    (tmp_path / "patch.py").write_text(PATCH)
    moments = Moments(str(tmp_path / "patch.py"), width=64, height=36, audio="patch")
    server = PathServer(moments, start_t=0.2)
    server.start()
    yield server
    moments.stop()
    server.close()


@pytest.fixture
def drawing(served, monkeypatch, tmp_path):
    create_gpu_context().release()
    monkeypatch.chdir(tmp_path)
    thread = threading.Thread(target=served.moments.run)
    thread.start()
    yield served
    served.moments.stop()
    thread.join(20)


@contextmanager
def served_by(show):
    """The page of a running show, a :class:`~oblique.path_ui.live.LiveShow`."""
    server = PathServer(show)
    server.start()
    try:
        yield server
    finally:
        show.close()
        server.close()


def request(server, path="", body=None, headers=None, secret=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    data = None if body is None else json.dumps(body)
    where = f"/{secret or server.secret}/{path}"
    connection.request("GET" if body is None else "POST", where, data, headers or {})
    answer = connection.getresponse()
    content = answer.read()
    connection.close()
    return answer, json.loads(content) if answer.getheader("Content-Type") == "application/json" else content


def finished(server, **asked):
    moment = request(server, "moment", asked)[1]
    end = time.monotonic() + 30
    while moment["state"] in ("waiting", "drawing"):
        assert time.monotonic() < end
        time.sleep(0.02)
        moment = request(server, f"moment/{moment['id']}")[1]
    return moment


def test_the_page_and_its_files_are_served(served):
    for path, name in (("", "index.html"), ("page.css", "page.css"), ("page.js", "page.js")):
        answer, content = request(served, path)
        assert answer.status == 200 and content == (STATIC / name).read_bytes()
        assert "default-src 'none'" in answer.getheader("Content-Security-Policy")
        assert answer.getheader("Cache-Control") == "no-store"
    assert request(served, "../server.py")[0].status == 404


@pytest.mark.parametrize(
    ("secret", "headers"),
    [
        ("wrong", {}),
        (None, {"Host": "evil.example:80"}),
        (None, {"Origin": "https://evil.example"}),
        (None, {"Sec-Fetch-Site": "cross-site"}),
    ],
)
def test_nobody_else_is_served(served, secret, headers):
    assert request(served, "about", secret=secret, headers=headers)[0].status == 403
    assert request(served, "moment", {"t": 1}, secret=secret, headers=headers)[0].status == 403
    assert served.moments.get(1) is None


def test_the_link_may_be_opened_from_another_page(served):
    opened = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}
    assert request(served, headers=opened)[0].status == 200
    assert request(served, "about", headers=opened)[0].status == 403


@pytest.mark.parametrize("body", [{}, [], {"t": "x"}, {"t": -1}, {"t": 1e999}, {"t": 1, "scene": 3}])
def test_a_bad_request_is_refused(served, body):
    assert request(served, "moment", body)[0].status == 400


def test_a_long_request_is_refused(served):
    assert request(served, "moment", {"t": 1, "scene": "x" * server_module._MOST_BYTES})[0].status == 413


def test_the_newest_request_takes_the_place_of_one_that_waits(served):
    first, second = (request(served, "moment", {"t": t})[1] for t in (1, 2))
    assert request(served, f"moment/{first['id']}")[1]["state"] == "dropped"
    assert request(served, f"moment/{second['id']}")[1]["state"] == "waiting"
    assert request(served, "moment", {"t": 2})[1]["id"] == second["id"]
    assert request(served, f"moment/{second['id']}/layout?width=600")[0].status == 409


def test_a_moment_is_drawn_with_its_scene_and_kept(drawing):
    moment = finished(drawing, t=0.2)
    assert [step["name"] for step in moment["steps"]] == ["ring", "level", "bloom", "grade"]
    assert [node["title"] for node in moment["nodes"]] == ["ring", "level", "finish"]
    assert moment["nodes"][0]["words"] == [{"text": "kick: radius", "heard": True}]
    radius = next(value for value in moment["steps"][0]["values"] if value["name"] == "radius")
    assert radius["bound"] and 0.1 <= radius["value"] <= 0.3

    layout = request(drawing, f"moment/{moment['id']}/layout?width=600")[1]
    assert len(layout["boxes"]) == 3 and len(layout["lines"]) == 2 and layout["width"] <= 600
    for path in ("step/0", "node/2"):
        answer, still = request(drawing, f"moment/{moment['id']}/{path}")
        assert answer.getheader("Content-Type") == "image/jpeg" and still[:2] == b"\xff\xd8"
    for path in ("step/9", "node/3", "step", "step/x", "other/0"):
        assert request(drawing, f"moment/{moment['id']}/{path}")[0].status == 404

    assert len(finished(drawing, t=0.2, scene="two")["steps"]) == 3
    assert request(drawing, "moment", {"t": 0.2})[1] == moment


def test_the_track_is_listened_to_after_the_first_moment(drawing):
    assert request(drawing, "about")[1]["track"] is None
    finished(drawing, t=0.0)
    end = time.monotonic() + 30
    while (about := request(drawing, "about")[1])["track"] is None:
        assert time.monotonic() < end
        time.sleep(0.05)
    assert (about["scenes"], about["initial_scene"], about["t"]) == (["one", "two"], "one", 0.2)
    assert len(about["track"]["levels"]) == 600 and about["track"]["duration"] > 1


def test_a_broken_patch_is_reported_and_drawn_again_once_it_is_mended(drawing, tmp_path):
    (tmp_path / "patch.py").write_text(PATCH.replace("features.kick)", "features.kik)"))
    moment = finished(drawing, t=0.1)
    assert moment["state"] == "failed" and "kik" in moment["error"]["message"]
    (tmp_path / "patch.py").write_text(PATCH)
    assert finished(drawing, t=0.1, again=True)["state"] == "done"


def test_the_command_line():
    args = build_parser().parse_args(
        ["path", "projects.umbra.patch", "--t", "3", "--no-browser", "--set", "a.b=1", "--stills"]
    )
    assert (args.patch, args.t, args.browser, args.set) == ("projects.umbra.patch", 3.0, False, {"a.b": 1.0})


def test_what_the_path_command_does_without_a_patch():
    args = build_parser().parse_args(["path"])
    assert args.patch is None and args.session is None and not args.stills
    assert main(["path", "projects.umbra.patch", "--session", "1"]) == 2
    assert main(["path", "--t", "-1"]) == 2
