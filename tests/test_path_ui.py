"""``oblique path``: what the page is served, and that nobody else is served."""

import json
from contextlib import contextmanager
from http.client import HTTPConnection

import pytest

from oblique.cli import build_parser, main
from oblique.path_ui import server as server_module
from oblique.path_ui.server import STATIC, PathServer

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


class StillShow:
    """A show that sends nothing."""

    asked = False

    def about(self):
        self.asked = True
        return {"patch": "a patch"}

    def get(self, number):
        return None

    def seek(self, t):
        self.asked = True

    def close(self):
        pass


@pytest.fixture
def served():
    with served_by(StillShow()) as server:
        yield server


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
    assert request(served, "seek", {"t": 1}, secret=secret, headers=headers)[0].status == 403
    assert not served.show.asked


def test_the_link_may_be_opened_from_another_page(served):
    opened = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}
    assert request(served, headers=opened)[0].status == 200
    assert request(served, "about", headers=opened)[0].status == 403


@pytest.mark.parametrize("body", [{}, [], "x"])
def test_a_bad_request_is_refused(served, body):
    assert request(served, "seek", body)[0].status == 400


def test_a_long_request_is_refused(served):
    assert request(served, "seek", {"t": "x" * server_module._MOST_BYTES})[0].status == 413


def test_what_is_not_there(served):
    for path in ("path/9", "path/x", "path", "path/9/other", "other"):
        assert request(served, path)[0].status == 404
    assert request(served, "other", {})[0].status == 404


def test_the_command_line():
    args = build_parser().parse_args(["path", "projects.umbra.patch", "--t", "3", "--no-browser", "--set", "a.b=1"])
    assert (args.patch, args.t, args.browser, args.set) == ("projects.umbra.patch", 3.0, False, {"a.b": 1.0})


def test_what_the_path_command_does_without_a_patch():
    args = build_parser().parse_args(["path"])
    assert args.patch is None and args.session is None
    assert main(["path", "projects.umbra.patch", "--session", "1"]) == 2
    assert main(["path", "projects.umbra.patch", "--t", "-1"]) == 2
