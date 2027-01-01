"""The light path of the running show: the ``path.*`` methods and events.

Nothing is read or copied unless a client has subscribed to ``path.frame``. When the last one leaves, in
whatever way, it ends, and the show draws at its own size again.
"""

from __future__ import annotations

import base64
import io
import os
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from PIL import Image

from oblique.control.protocol import MAX_LINE
from oblique.control.server import number
from oblique.core.errors import ObliqueError
from oblique.core.inputs_view import sound
from oblique.core.live_path import LivePath, PathFrame, Sheet
from oblique.core.logger import warning
from oblique.core.patch_loader import file_reference
from oblique.core.renderer import target_pool
from oblique.inputs.device.elektron.machine_input import heard_machines

if TYPE_CHECKING:
    from oblique.control.show import Show

_PACKERS = 3  # threads; a frame that finds them all busy is not sent
_QUALITIES = (85, 60, 30)  # of the JPEGs: the first that fits into a message
_ROOM = MAX_LINE - 50_000  # bytes for the pictures of a frame
_STARTING_S = 20.0  # for the page's server to say its address


def install(show: Show) -> None:
    _Path(show)


class _Path:
    """The path of one show, and the process that serves its page."""

    def __init__(self, show: Show) -> None:
        self._show, self._server, self._runner = show, show.server, show.runner
        self._path: LivePath | None = None  # while somebody wants the frames
        self._chosen: list[str] = []
        self._alone = False
        self._own_scale = show.engine.render_scale
        self._scale: float | None = None  # what the page wants instead
        self._told: tuple[int, object] = (0, None)  # version of the path that clients know, and its sound
        self._packers = ThreadPoolExecutor(_PACKERS, thread_name_prefix="light-path")
        self._packing: list[Future] = []
        self._drawn: deque[float] = deque()  # when, over the last second
        self._sending = threading.Lock()
        self._sent = -1  # the newest frame that went out
        self._page: subprocess.Popen[str] | None = None
        self._link = ""
        self._server.register("path.get", self.describe)
        self._server.register("path.choose", self.choose)
        self._server.register("path.scale", self.scale)
        self._server.register("path.open", self.open)
        show.on_frame(self.follow)
        show.on_close(self.close)
        if show.light_path:
            try:
                self.open().add_done_callback(_report)
            except ObliqueError as exc:
                warning(str(exc))

    def describe(self) -> dict[str, Any] | None:
        data = self._path.to_dict() if self._path is not None else None
        audio = self._runner.source
        path = getattr(getattr(audio, "source", None), "path", None)
        patch = file_reference(self._show.loaded)
        return data and {**data, "patch": patch, "audio": path, "live_audio": bool(getattr(audio, "is_live", False))}

    def choose(self, steps: list[str] | None = None, alone: bool = False) -> dict[str, Any]:
        steps = [] if steps is None else steps
        if not isinstance(steps, list) or not all(isinstance(name, str) for name in steps):
            raise ObliqueError("USAGE_ERROR", "steps must be a list of names.")
        if not isinstance(alone, bool):
            raise ObliqueError("USAGE_ERROR", "alone must be true or false.")
        self._chosen, self._alone = steps, alone
        self._apply()
        return {"steps": steps, "alone": alone}

    def scale(self, scale: float | None = None) -> dict[str, float]:
        if scale is not None and not 0.1 <= number("scale", scale) <= 1.0:
            raise ObliqueError("USAGE_ERROR", f"scale is from 0.1 to 1, got {scale:g}.")
        self._scale = scale
        self._apply()
        return {"scale": self._show.engine.render_scale}

    def _apply(self) -> None:
        """Bring the reading and the size of the drawing in line with what the page wants."""
        scale = self._own_scale
        if self._path is not None:
            self._path.chosen, self._path.alone = self._chosen, self._alone
            scale = 1.0 if self._alone else self._scale or self._own_scale
        self._show.engine.render_scale = scale

    # -- The frames ------------------------------------------------------------

    def follow(self, dt: float) -> None:
        """Before every frame: start or stop reading, and send the frame before."""
        if not self._server.wanted("path.frame"):
            self._stop()
            return
        path = self._path
        if path is None:
            path = self._path = LivePath(self._runner.ctx, target_pool())
            self._told, self._sent = (0, None), -1
            self._drawn.clear()
            self._apply()
            self._runner.observer = path.frame
            return
        path.offer(self._show.previews)
        now = time.monotonic()
        self._drawn.append(now)
        while now - self._drawn[0] > 1.0 and len(self._drawn) > 2:
            self._drawn.popleft()
        fps = (len(self._drawn) - 1) / (now - self._drawn[0]) if now > self._drawn[0] else 0.0
        frame = path.collect()
        if path.version and self._told != (path.version, self._runner.source):
            self._told = path.version, self._runner.source
            self._server.publish("path.changed", self.describe())
        self._server.set_status("drawing", {"size": self._runner.size, "scale": self._show.engine.render_scale})
        self._packing = [job for job in self._packing if not job.done()]
        if frame is not None and len(self._packing) < _PACKERS:
            self._packing.append(self._packers.submit(self._send, frame, {"fps": fps, "inputs": self._inputs(frame)}))

    def _stop(self) -> None:
        if self._path is not None:
            self._runner.observer = None
            self._path.release()
            self._path, self._alone, self._scale = None, False, None
            self._show.previews = []
            self._server.set_status("drawing", None)
            self._apply()

    def _inputs(self, frame: PathFrame) -> dict[str, Any]:
        gear = frame.gear and {"beat": round(frame.gear.beat, 3), "bpm": round(frame.gear.bpm, 1)}
        return {
            "sound": sound(self._runner.source, frame.audio_time),
            "features": frame.features,
            "controls": self._show.midi.controls(),
            "gear": gear,
            "machines": [heard.describe() for heard in heard_machines(self._show.reloader.patch.inputs)],
        }

    def _send(self, frame: PathFrame, about: dict[str, Any]) -> None:
        data = pack(frame) | about
        with self._sending:
            if frame.index > self._sent:
                self._sent = frame.index
                self._server.publish("path.frame", data)

    # -- The page --------------------------------------------------------------

    def open(self, browser: bool = True) -> Future:
        if not self._show.control:
            hint = "Start the show without --no-control."
            raise ObliqueError("METHOD_NOT_AVAILABLE", "The page needs the control socket.", hint)
        return self._server.defer(self._open, browser)

    def _open(self, browser: bool) -> dict[str, str]:
        if self._page is None or self._page.poll() is not None:
            command = [sys.executable, "-m", "oblique.cli", "path", "--session", str(os.getpid()), "--no-browser"]
            page = self._page = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
            )
            overdue = threading.Timer(_STARTING_S, page.kill)
            overdue.start()
            self._link = next((word for word in page.stdout.readline().split() if word.startswith("http")), "")
            overdue.cancel()
            if not self._link:
                page.kill()
                raise ObliqueError("INTERNAL", "The light path page did not start.", "Try 'oblique path' in a shell.")
        if browser:
            webbrowser.open(self._link)
        return {"url": self._link}

    def close(self) -> None:
        self._packers.shutdown(wait=False, cancel_futures=True)
        if self._page is not None and self._page.poll() is None:
            self._page.terminate()


def pack(frame: PathFrame) -> dict[str, Any]:
    """*frame* as the data of ``path.frame``."""
    for quality in _QUALITIES:
        pictures = {name: _jpeg(sheet, pixels, quality) for name, (sheet, pixels) in frame.sheets.items()}
        if sum(map(len, pictures.values())) < _ROOM:
            break
    else:
        pictures = {}
    sheets = {
        name: {"cell": frame.sheets[name][0].cell, "columns": frame.sheets[name][0].columns, "jpeg": picture}
        for name, picture in pictures.items()
    }
    parts = {"version": frame.version, "frame": frame.index, "t": frame.t, "chosen": frame.chosen}
    return {**parts, "values": frame.values, "sheets": sheets}


def _jpeg(sheet: Sheet, pixels: bytes, quality: int) -> str:
    packed = io.BytesIO()
    Image.frombuffer("RGB", sheet.size, pixels, "raw", "RGBX", 0, 1).save(packed, "JPEG", quality=quality)
    return base64.b64encode(packed.getvalue()).decode("ascii")


def _report(done: Future) -> None:
    if done.exception() is not None:
        warning(f"The light path page: {done.exception()}")
