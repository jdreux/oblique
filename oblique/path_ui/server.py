"""Serves the light path page to a browser on this computer, and to nothing else.

The address of the page holds a secret, made anew for each run, and everything is served below it.
A request is also refused unless it is addressed to this computer by a local name, which stops a
website from reaching the server through a name of its own, and if the browser says that another
site sent it.

======================================  ==========================================================
``GET  /<secret>/``                     The page, and ``page.css`` and ``page.js`` beside it
``GET  /<secret>/about``                The patch, its scenes, and the track once it is listened to
``GET  /<secret>/live``                 The newest frame but ``?after=<number>``; waits up to a second
``GET  /<secret>/path/<version>``       The steps and nodes of the path that a frame belongs to
``GET  /<secret>/path/<version>/layout``  Where its pictures and lines go: across, or down for ``?width=<pixels>``
``GET  /<secret>/values``               The values that can be set, by key, each with its range
``GET  /<secret>/presets``              The names of the presets of the patch
``GET  /<secret>/settings``             The MIDI inputs and what is mapped, and the version of Oblique
``POST /<secret>/choose``               ``{"steps": ["water"], "alone": false}``: copy these large, or nothing else
``POST /<secret>/set``                  ``{"key": "water.depth", "value": 0.4}``: set a value of the running show
``POST /<secret>/widen``                ``{"key": "water.depth", "to": 4}``: let a value go that far
``POST /<secret>/reset``                ``{"keys": ["water.depth"]}``: let the patch decide them again
``POST /<secret>/choices``              ``{"module": "ring"}``: draw what it could be instead; ``null`` ends it
``POST /<secret>/swap``                 ``{"module": "ring", "to": "CalabiYau"}``: show another module in its place
``POST /<secret>/drop``                 ``{"module": "ring"}``: show the patch without it
``POST /<secret>/undo``                 ``{}``: take the last swap, drop or reload back. ``redo`` makes it again
``POST /<secret>/discard``              ``{}``: show the code alone. ``resume`` makes the changes of an earlier show
``POST /<secret>/keep``                 ``{}``: save the changes again, after that has failed
``POST /<secret>/hand``                 ``{}``: ask the agent to write the changes into the code
``POST /<secret>/save_state``           ``{}``: keep changes and values, for ``reload_state`` to go back to
``POST /<secret>/scale``                ``{"scale": 0.5}``: draw the patch at half its width and height; 2 is twice
``POST /<secret>/panel``                ``{"width": 560}``: the width of the side panel; ``null``: its own
``POST /<secret>/seek``                 ``{"t": 8.0}``: move the show in the track
``POST /<secret>/pause``                ``{"on": true}``: stop where it is; ``false``: go on from there
``POST /<secret>/scene``                ``{"name": "drift"}``: fade to a scene
``POST /<secret>/machine``              ``{"name": "tonverk"}``: hear that machine; ``null``: the patch's own sound
``POST /<secret>/blackout``             ``{}``: turn the output black, or bring it back
``POST /<secret>/save``                 ``{"name": "warm"}``: keep the values as a preset
``POST /<secret>/load``                 ``{"name": "warm", "morph_s": 4}``: move the values to those of a preset
``POST /<secret>/learn``                ``{"key": "water.depth"}``, or an action: bind the next MIDI control moved
``POST /<secret>/listen``               ``{"wanted": "all"}``, ``"none"`` or part of a name: the MIDI inputs to hear
``POST /<secret>/cancel``               ``{}``: wait for no control. ``unmap`` takes what ``learn`` does, and undoes it
======================================  ==========================================================
"""

from __future__ import annotations

import json
import math
import secrets
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from oblique.control.client import ControlClient
from oblique.core.errors import ObliqueError
from oblique.path_ui.live import LiveShow
from oblique.path_ui.remembered import remember

STATIC = Path(__file__).with_name("static")
_FILES = {
    "": ("index.html", "text/html; charset=utf-8"),
    "page.css": ("page.css", "text/css; charset=utf-8"),
    "page.js": ("page.js", "text/javascript; charset=utf-8"),
}
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_EDITS = {  # and what each needs
    "choices": ("module",),
    "swap": ("module", "to"),
    "drop": ("module",),
    **dict.fromkeys(("undo", "redo", "discard", "resume", "keep", "hand", "save_state", "reload_state"), ()),
}
_ASK: dict[str, Callable[[LiveShow], Any]] = {
    "values": lambda show: show.values(),
    "presets": lambda show: show.presets(),
    "settings": lambda show: show.settings(),
}
_STEER: dict[str, Callable[[LiveShow, dict[str, Any]], Any]] = {
    "choose": lambda show, asked: show.choose(asked["steps"], asked.get("alone", False)),
    "set": lambda show, asked: show.set(asked["key"], asked["value"]),
    "widen": lambda show, asked: show.widen(asked["key"], asked["to"]),
    "reset": lambda show, asked: show.reset(asked["keys"]),
    "scale": lambda show, asked: _keep("scale", asked["scale"], show.scale),
    "panel": lambda show, asked: remember("panel", asked["width"]),
    "seek": lambda show, asked: show.seek(asked["t"]),
    "pause": lambda show, asked: show.pause(asked["on"]),
    "scene": lambda show, asked: show.go(asked["name"]),
    "machine": lambda show, asked: show.use(asked["name"]),
    "blackout": lambda show, asked: show.blackout(),
    "save": lambda show, asked: show.save_preset(asked["name"]),
    "load": lambda show, asked: show.load_preset(asked["name"], asked["morph_s"]),
    "learn": lambda show, asked: show.learn(_target(asked)),
    "listen": lambda show, asked: _keep("midi", asked["wanted"], show.listen_to),
    "cancel": lambda show, asked: show.cancel_learning(),
    "unmap": lambda show, asked: show.unmap(_target(asked)),
}
_EDIT_S = 60.0  # that the show may take to draw a patch that was changed
_MOST_BYTES = 10_000  # of a request's body
_WIDTHS = (200.0, 10_000.0)
_LAST_WORDS_S = 2.0  # for the page to hear that the show has ended


class _Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class PathServer(ThreadingHTTPServer):
    """The page of *show* at :attr:`url`, from :meth:`start` to :meth:`close`."""

    daemon_threads = True

    def __init__(self, show: LiveShow, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.show = show
        self.secret = secrets.token_urlsafe(24)
        self.url = f"http://127.0.0.1:{self.server_port}/{self.secret}/"

    def start(self) -> None:
        threading.Thread(target=self.serve_forever, name="path-page", daemon=True).start()

    def close(self) -> None:
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: PathServer
    protocol_version = "HTTP/1.1"  # a page that follows a show asks 60 times a second, on one connection

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _answer(self, handle: Any) -> None:
        try:
            url = urlsplit(self.path)
            kind, body = handle(self._inside(url.path), parse_qs(url.query))
            status = 200
        except _Refused as refusal:
            status, kind, body = refusal.status, "application/json", _json({"message": str(refusal)})
            self.close_connection = True  # what it sent may not have been read
        try:
            self.send_response(status)
            for name, value in {**_HEADERS, "Content-Type": kind, "Content-Length": str(len(body))}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page was closed

    def _inside(self, path: str) -> list[str]:
        """The parts of *path* below the secret, once the request may be answered."""
        port = self.server.server_port
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise _Refused(403, "This page is only served to this computer.")
        secret, _, rest = path.lstrip("/").partition("/")
        if not secrets.compare_digest(secret.encode(), self.server.secret.encode()):
            raise _Refused(403, "Open the link that 'oblique path' printed.")
        opened = self.command == "GET" and rest == "" and self.headers.get("Sec-Fetch-Mode") == "navigate"
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none") and not opened:
            raise _Refused(403, "Another site sent this request.")
        if self.headers.get("Origin", f"http://{host}") != f"http://{host}":
            raise _Refused(403, "Another site sent this request.")
        return rest.split("/")

    def _get(self, parts: list[str], query: dict[str, list[str]]) -> tuple[str, bytes]:
        show = self.server.show
        if len(parts) == 1 and parts[0] in _FILES:
            name, kind = _FILES[parts[0]]
            return kind, (STATIC / name).read_bytes()
        if parts == ["about"]:
            return "application/json", _json(show.about())
        if parts == ["live"]:
            return "application/octet-stream", show.newest(_number(query.get("after", ["0"])[0]))
        if len(parts) == 1 and parts[0] in _ASK:
            try:
                return "application/json", _json(_ASK[parts[0]](show))
            except ObliqueError as exc:  # it has just ended
                raise _Refused(409, exc.message) from exc
        if parts[0] != "path" or len(parts) not in (2, 3) or parts[2:] not in ([], ["layout"]):
            raise _Refused(404, "There is nothing here.")
        version = show.get(_number(parts[1]))
        if version is None:
            raise _Refused(404, "This path is no longer kept.")
        return "application/json", _json(version.layout(_width(query)) if parts[2:] else version.to_dict())

    def _post(self, parts: list[str], query: dict[str, list[str]]) -> tuple[str, bytes]:
        if len(parts) != 1 or parts[0] not in {**_STEER, **_EDITS}:
            raise _Refused(404, "There is nothing here.")
        length = _number(self.headers.get("Content-Length", ""))
        if length > _MOST_BYTES:
            raise _Refused(413, "The request is too long.")
        try:
            asked = json.loads(self.rfile.read(length))
            return "application/json", _json(self._steer(self.server.show, parts[0], asked))
        except (ValueError, TypeError, KeyError, AttributeError):
            raise _Refused(400, "The request lacks something, or is no JSON object.") from None

    @staticmethod
    def _steer(show: LiveShow, what: str, asked: dict[str, Any]) -> dict[str, Any]:
        """Pass on what the page wants of the running show, which checks the values."""
        try:
            if what in _EDITS:
                return show.edit(what, **{name: asked[name] for name in _EDITS[what]})
            return _STEER[what](show, asked) or {}
        except ObliqueError as exc:
            raise _Refused(409, exc.message) from exc

    def log_message(self, format: str, *args: Any) -> None:
        """Say nothing: the lines would hold the secret."""


def _target(asked: dict[str, Any]) -> dict[str, Any]:
    """What a MIDI control is for: a value or an action."""
    return {name: asked[name] for name in ("key", "action", "args") if name in asked}


def _keep(name: str, value: Any, use: Callable[[Any], Any]) -> Any:
    """Use a setting, and keep it for the patches after this one if the show took it."""
    answer = use(value)
    remember(name, value)
    return answer


def _json(value: Any) -> bytes:
    return json.dumps(value).encode()


def _number(text: str) -> int:
    if not (text.isascii() and text.isdecimal()):
        raise _Refused(404, "There is nothing here.")
    return int(text)


def _width(query: dict[str, list[str]]) -> float | None:
    if "width" not in query:
        return None
    try:
        width = float(query["width"][0])
    except ValueError:
        width = math.nan
    if not _WIDTHS[0] <= width <= _WIDTHS[1]:
        raise _Refused(400, f"Give a width from {_WIDTHS[0]:g} to {_WIDTHS[1]:g} pixels.")
    return width


def serve_show(session: str, *, port: int, browser: bool) -> None:
    """Serve the page of the running show *session* until that ends, or until Ctrl-C."""
    show = LiveShow(ControlClient.connect(session, role="artist", timeout=_EDIT_S))
    server = PathServer(show, port=port)
    server.start()
    print(f"The light path of {show.patch}, live: {server.url}\nCtrl-C ends the page. The show goes on.", flush=True)
    if browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        show.wait()
        time.sleep(_LAST_WORDS_S)
    except KeyboardInterrupt:
        pass
    finally:
        show.close()
        server.close()
