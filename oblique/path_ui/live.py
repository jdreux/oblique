"""The running show as the page sees it: the newest frame, the path it belongs to, and the track."""

from __future__ import annotations

import base64
import json
import threading
from collections import OrderedDict
from typing import Any

from oblique.control.client import ControlClient
from oblique.core.errors import ObliqueError
from oblique.core.light_path import Step
from oblique.core.light_path_layout import fold
from oblique.path_ui.moments import Moment, listen_to

_KEPT = 4  # paths, for requests that were on their way when the path changed
_WAIT_S = 1.0  # for a new frame, before the page is told that there is none
_STATUS = ("error", "scene", "reload", "audio", "frozen", "drawing", "midi", "gear")  # the entries that the page shows


class LiveShow:
    """What the page asks of the show at the other end of *client*. Any thread may call it."""

    live = True

    def __init__(self, client: ControlClient) -> None:
        self._client = client
        self.patch = client.call("hello")["patch"]
        self._changed = threading.Condition()  # guards what follows
        self._paths: OrderedDict[int, Moment] = OrderedDict()  # by version
        self._trails: list[str] = []
        self._frame: dict[str, Any] | None = None
        self._number = 0  # of the frame, from 1
        self._status: dict[str, Any] = {}
        self._scenes: list[str] = []
        self._track: dict[str, Any] | None = None
        self._audio: str | None = None  # the file that the track is of, "" for none
        self._reader = threading.Thread(target=self._follow, name="path-show", daemon=True)
        self._reader.start()
        client.call("subscribe", events=["path.changed", "path.frame", "status"])
        path = client.call("path.get")
        if path:
            self._take_path(path)

    @property
    def ended(self) -> bool:
        return self._client.closed

    def wait(self) -> None:
        """Until the show has ended."""
        while self._reader.is_alive():
            self._reader.join(0.5)  # wakes now and then, so that Ctrl-C is seen

    def close(self) -> None:
        self._client.close()

    # -- What the page gets ----------------------------------------------------

    def about(self) -> dict[str, Any]:
        with self._changed:
            scene = (self._status.get("scene") or {}).get("name")
            return {
                "patch": self.patch,
                "live": True,
                "scenes": self._scenes,
                "initial_scene": scene,
                "track": self._track,
            }

    def get(self, number: int) -> Moment | None:
        with self._changed:
            return self._paths.get(number)

    def newest(self, after: int) -> bytes:
        """The newest frame if it is not number *after*, waiting for one if need be, with the state of the show.

        It is a JSON object after its length in four bytes, and then the JPEGs that its ``sheets`` name.
        """
        with self._changed:
            self._changed.wait_for(lambda: self._number != after or self.ended, _WAIT_S)
            number, frame = self._number, self._frame
            state = {name: self._status.get(name) for name in _STATUS}
            about = {"number": number, "ended": self.ended, "status": state, "trails": self._trails}
        pictures: list[bytes] = []
        if frame is not None and number != after:
            sheets = []
            for name, sheet in frame["sheets"].items():
                pictures.append(base64.b64decode(sheet["jpeg"]))
                parts = {"cell": sheet["cell"], "columns": sheet["columns"], "bytes": len(pictures[-1])}
                sheets.append({"name": name, **parts})
            about |= {**frame, "sheets": sheets}
        head = json.dumps(about).encode()
        return b"".join([len(head).to_bytes(4, "big"), head, *pictures])

    # -- What the page asks for ------------------------------------------------

    def choose(self, steps: list[str], alone: bool) -> None:
        self._client.call("path.choose", steps=steps, alone=alone)

    def scale(self, scale: float) -> None:
        self._client.call("path.scale", scale=scale)

    def seek(self, t: float) -> None:
        self._client.call("seek", t=t)

    def go(self, scene: str) -> None:
        self._client.call("scene.go", name=scene)

    # -- What the show says ----------------------------------------------------

    def _follow(self) -> None:
        for event in self._client.events():
            if event.name == "path.changed":
                self._take_path(event.data)
            else:
                with self._changed:
                    if event.name == "status":
                        self._status |= event.data
                    else:
                        self._frame = event.data
                        self._number += 1
                        self._changed.notify_all()
        with self._changed:
            self._changed.notify_all()

    def _take_path(self, path: dict[str, Any]) -> None:
        moment = Moment(path["version"], 0.0, None, state="done", steps=path["steps"], aspect=path["aspect"])
        moment.nodes = fold([Step.from_dict(step) for step in path["steps"]])
        try:
            scenes = [scene["name"] for scene in self._client.call("scene.list")]
        except ObliqueError:  # it has just ended
            scenes = []
        audio = path["audio"] or ""
        with self._changed:
            self._paths[moment.id] = moment
            self._paths.move_to_end(moment.id)
            while len(self._paths) > _KEPT:
                self._paths.popitem(last=False)
            self._trails, self._scenes = path["trails"], scenes
            heard, self._audio = self._audio, audio
        if audio != heard:
            threading.Thread(target=self._listen, args=(audio,), name="path-track", daemon=True).start()

    def _listen(self, file: str) -> None:
        from oblique.inputs.audio.core.audio_file_input import AudioFileInput

        try:
            track = listen_to(AudioFileInput(file) if file else None)
        except (ObliqueError, OSError, RuntimeError):
            track = listen_to(None)
        with self._changed:
            if file == self._audio:
                self._track = track
