"""Serves the light path page to a browser on this computer, and to nothing else.

The address of the page holds a secret, made anew for each run, and everything is served below it.
A request is also refused unless it is addressed to this computer by a local name, which stops a
website from reaching the server through a name of its own, and if the browser says that another
site sent it.

======================================  ==========================================================
``GET  /<secret>/``                     The page, and ``page.css`` and ``page.js`` beside it
``GET  /<secret>/about``                The patch, its scenes, and the track once it is listened to
``POST /<secret>/moment``               ``{"t": 8.0, "scene": null, "again": false}``: draw a moment
``GET  /<secret>/moment/<id>``          How far it is, and its steps and nodes once it is done
``GET  /<secret>/moment/<id>/layout``   Where its stills and lines go, for ``?width=<pixels>``
``GET  /<secret>/moment/<id>/step/<n>`` The still of a step, and ``node/<n>`` that of a node
======================================  ==========================================================

The page of a running show (:class:`~oblique.path_ui.live.LiveShow`) has no moments to ask for. A version of
its path is served as a moment that is done, without stills, and the rest is this:

======================================  ==========================================================
``GET  /<secret>/live``                 The newest frame but ``?after=<number>``; waits up to a second
``POST /<secret>/choose``               ``{"steps": ["water"], "alone": false}``: copy these large, or nothing else
``POST /<secret>/scale``                ``{"scale": 0.5}``: draw the patch at half its width and height
``POST /<secret>/seek``                 ``{"t": 8.0}``: move the show in the track
``POST /<secret>/scene``                ``{"name": "drift"}``: fade to a scene
======================================  ==========================================================
"""

from __future__ import annotations

import json
import math
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from oblique.control.client import ControlClient
from oblique.core.errors import ObliqueError
from oblique.path_ui.live import LiveShow
from oblique.path_ui.moments import Moment, Moments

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
_MOST_BYTES = 10_000  # of a request's body
_WIDTHS = (200.0, 10_000.0)
_LAST_WORDS_S = 2.0  # for the page to hear that the show has ended


class _Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class PathServer(ThreadingHTTPServer):
    """The page of *moments* at :attr:`url`, from :meth:`start` to :meth:`close`."""

    daemon_threads = True

    def __init__(self, moments: Moments | LiveShow, start_t: float = 0.0, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.moments, self.start_t = moments, start_t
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
        moments = self.server.moments
        if len(parts) == 1 and parts[0] in _FILES:
            name, kind = _FILES[parts[0]]
            return kind, (STATIC / name).read_bytes()
        if parts == ["about"]:
            return "application/json", _json({**moments.about(), "t": self.server.start_t})
        if parts == ["live"] and moments.live:
            return "application/octet-stream", moments.newest(_number(query.get("after", ["0"])[0]))
        if parts[0] != "moment" or not 2 <= len(parts) <= 4:
            raise _Refused(404, "There is nothing here.")
        moment = moments.get(_number(parts[1]))
        if moment is None:
            raise _Refused(404, "This moment is no longer kept.")
        if len(parts) == 2:
            return "application/json", _json(moment.to_dict())
        if moment.state != "done":
            raise _Refused(409, "This moment is not drawn yet.")
        if parts[2:] == ["layout"]:
            return "application/json", _json(moment.layout(_width(query)))
        return "image/jpeg", _picture(moment, parts[2:])

    def _post(self, parts: list[str], query: dict[str, list[str]]) -> tuple[str, bytes]:
        moments = self.server.moments
        if len(parts) != 1 or parts[0] not in (("choose", "scale", "seek", "scene") if moments.live else ("moment",)):
            raise _Refused(404, "There is nothing here.")
        length = _number(self.headers.get("Content-Length", ""))
        if length > _MOST_BYTES:
            raise _Refused(413, "The request is too long.")
        try:
            asked = json.loads(self.rfile.read(length))
            if moments.live:
                return "application/json", _json(self._steer(moments, parts[0], asked))
            t, scene = float(asked["t"]), asked.get("scene")
        except (ValueError, TypeError, KeyError, AttributeError):
            raise _Refused(400, "The request lacks something, or is no JSON object.") from None
        if not (math.isfinite(t) and t >= 0) or not isinstance(scene, (str, type(None))):
            raise _Refused(400, "Send a time t in seconds, from 0, and the name of a scene.")
        moment = moments.ask(t, scene, again=asked.get("again") is True)
        return "application/json", _json(moment.to_dict())

    @staticmethod
    def _steer(show: LiveShow, what: str, asked: dict[str, Any]) -> dict[str, Any]:
        """Pass on what the page wants of the running show, which checks the values."""
        try:
            if what == "choose":
                show.choose(asked["steps"], asked.get("alone", False))
            elif what == "scale":
                show.scale(asked["scale"])
            elif what == "seek":
                show.seek(asked["t"])
            else:
                show.go(asked["name"])
        except ObliqueError as exc:
            raise _Refused(409, exc.message) from exc
        return {}

    def log_message(self, format: str, *args: Any) -> None:
        """Say nothing: the lines would hold the secret."""


def _json(value: Any) -> bytes:
    return json.dumps(value).encode()


def _number(text: str) -> int:
    if not (text.isascii() and text.isdecimal()):
        raise _Refused(404, "There is nothing here.")
    return int(text)


def _width(query: dict[str, list[str]]) -> float:
    try:
        width = float(query["width"][0])
    except (KeyError, ValueError):
        width = math.nan
    if not _WIDTHS[0] <= width <= _WIDTHS[1]:
        raise _Refused(400, f"Give a width from {_WIDTHS[0]:g} to {_WIDTHS[1]:g} pixels.")
    return width


def _picture(moment: Moment, parts: list[str]) -> bytes:
    pictures = {"step": moment.stills, "node": moment.faces}.get(parts[0])
    index = _number(parts[1]) if len(parts) == 2 else -1
    if pictures is None or not 0 <= index < len(pictures):
        raise _Refused(404, "There is nothing here.")
    return pictures[index]


def serve(moments: Moments, *, t: float, port: int, browser: bool) -> None:
    """Serve the page until Ctrl-C. Drawing happens here, on the calling thread."""
    server = PathServer(moments, t, port)
    server.start()
    print(f"The light path of {moments.patch}: {server.url}\nCtrl-C ends it.", flush=True)
    moments.ask(t, None)
    if browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        moments.run()
    except KeyboardInterrupt:
        pass
    finally:
        moments.stop()
        server.close()


def serve_show(session: str, *, port: int, browser: bool) -> None:
    """Serve the page of the running show *session* until that ends, or until Ctrl-C."""
    show = LiveShow(ControlClient.connect(session, role="artist"))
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
