"""The running show as the page sees it: the newest frame, the path it belongs to, and the track."""

from __future__ import annotations

import base64
import dataclasses
import json
import subprocess
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from functools import cache
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from oblique.control.client import ControlClient
from oblique.core.contact_sheet import analyse_audio
from oblique.core.errors import ObliqueError
from oblique.core.light_path import Step
from oblique.core.light_path_layout import Node, fold, lay_across, lay_out, sound_lines
from oblique.path_ui.remembered import recall

if TYPE_CHECKING:
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

LISTENED_S = 600.0  # of the track, from its start
WITHOUT_AUDIO_S = 60.0  # length of the time line then
LEVELS = 600  # points of the loudness curve
TEXT_LINE = 18  # height of a line of words on the page
_KEPT = 4  # paths, for requests that were on their way when the path changed
_HEARD_S = 120.0  # of live sound, that is kept
_HEARD_STEP_S = 0.2
_QUIET = 0.05  # the level that fills the line at least, so that hiss does not
_WAIT_S = 1.0  # for a new frame, before the page is told that there is none
_STATUS = (
    "error",
    "scene",
    "reload",
    "audio",
    "frozen",
    "paused",
    "blackout",
    "drawing",
    "midi",
    "gear",
    "edits",
    "plugged_in",
)  # shown by the page


@dataclass
class PathVersion:
    """The path as it was from one change to the next."""

    id: int
    patch: str  # its file
    steps: list[dict[str, Any]]
    nodes: list[Node]
    aspect: float

    def to_dict(self) -> dict[str, Any]:
        """What the page gets: everything but the pictures, which come with the frames."""
        number = {step["name"]: index for index, step in enumerate(self.steps)}
        nodes = [
            {
                "title": node.title,
                "kind": node.kind,
                "steps": [number[step.name] for step in node.steps],
                "inputs": node.inputs,
                "words": [{"text": text, "heard": heard} for text, heard in sound_lines(node)],
            }
            for node in self.nodes
        ]
        return {"id": self.id, "patch": self.patch, "steps": self.steps, "nodes": nodes}

    def layout(self, width: float | None) -> dict[str, Any]:
        """Where everything goes on the map: from left to right, or down where only *width* pixels are free."""
        if width is None:
            return dataclasses.asdict(lay_across(self.nodes, self.aspect))
        return dataclasses.asdict(lay_out(self.nodes, self.aspect, width=width, text_line=TEXT_LINE))


class Heard:
    """The loudness of live sound over the last two minutes, as there is no file to read it from."""

    def __init__(self) -> None:
        self._levels: deque[float] = deque(maxlen=round(_HEARD_S / _HEARD_STEP_S))
        self._step = 0  # number of the newest, since the show began

    def add(self, t: float, level: float) -> None:
        step = int(t / _HEARD_STEP_S)
        if step < self._step:  # the show began again
            self._levels.clear()
        if self._levels and step == self._step:
            self._levels[-1] = max(self._levels[-1], level)
            return
        missed = step - self._step - 1 if self._levels else 0  # frames that did not come: hold the last level
        self._levels.extend([self._levels[-1]] * min(missed, self._levels.maxlen) if missed else [])
        self._levels.append(level)
        self._step = step

    def track(self) -> dict[str, Any]:
        """As :func:`listen_to` gives a file, with the newest sound last."""
        top = max(_QUIET, *self._levels) if self._levels else _QUIET
        levels = [round(level / top, 3) for level in self._levels]
        return {"duration": _HEARD_S, "levels": levels, "kicks": [], "live": True, "step": _HEARD_STEP_S}


class LiveShow:
    """What the page asks of the show at the other end of *client*. Any thread may call it."""

    def __init__(self, client: ControlClient) -> None:
        self._client = client
        self.patch = client.call("hello")["patch"]
        self._changed = threading.Condition()  # guards what follows
        self._paths: OrderedDict[int, PathVersion] = OrderedDict()  # by version
        self._trails: list[str] = []
        self._frame: dict[str, Any] | None = None
        self._number = 0  # of the frame, from 1
        self._turns = 0  # how often the show has stopped or gone on, which the page should know at once
        self._sheets: dict[str, tuple[int, dict[str, Any]]] = {}  # the newest of each name, with its frame's number
        self._status: dict[str, Any] = {}
        self._scenes: list[str] = []
        self._track: dict[str, Any] | None = None
        self._audio: str | None = None  # the file that the track is of, "" for none
        self._sounds = 0  # that the show has had, so that the page knows of another
        self._heard: Heard | None = None  # with live sound, instead of the track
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
                "scenes": self._scenes,
                "initial_scene": scene,
                "track": self._heard.track() if self._heard else self._track,
                "panel": recall("panel"),
            }

    def get(self, number: int) -> PathVersion | None:
        with self._changed:
            return self._paths.get(number)

    def newest(self, after: int) -> bytes:
        """The newest frame if it is not number *after*, waiting for one if need be, with the state of the show.

        It is a JSON object after its length in four bytes, and then the JPEGs that its ``sheets`` name. Not every
        frame has all of them. A sheet that came since *after* is added, or a page that sees every second frame
        might never get it.
        """
        with self._changed:
            turns = self._turns
            self._changed.wait_for(lambda: self._number != after or self._turns != turns or self.ended, _WAIT_S)
            number, frame = self._number, self._frame
            state = {name: self._status.get(name) for name in _STATUS}
            newer = {name: sheet for name, (came, sheet) in self._sheets.items() if came > after}
            about = {"number": number, "ended": self.ended, "status": state, "trails": self._trails}
            about["sounds"] = self._sounds
        pictures: list[bytes] = []
        if frame is not None and number != after:
            sheets = []
            for name, sheet in newer.items():
                pictures.append(base64.b64decode(sheet["jpeg"]))
                parts = {"cell": sheet["cell"], "columns": sheet["columns"], "bytes": len(pictures[-1])}
                sheets.append({"name": name, **parts})
            about |= {**frame, "sheets": sheets}
        head = json.dumps(about).encode()
        return b"".join([len(head).to_bytes(4, "big"), head, *pictures])

    def values(self) -> dict[str, dict[str, Any]]:
        """The values that can be set, by key."""
        told = ("value", "min", "max", "bound", "set", "widens")
        return {entry["key"]: {name: entry[name] for name in told} for entry in self._client.call("params.list")}

    # -- What the page asks for ------------------------------------------------

    def set(self, key: str, value: float) -> None:
        self._client.call("params.set", key=key, value=value)

    def widen(self, key: str, to: float) -> dict[str, Any]:
        """Let a value go as far as *to*. A reset takes that back."""
        return self._client.call("params.widen", key=key, to=to)

    def reset(self, keys: list[str]) -> None:
        self._client.call("params.reset", keys=keys)

    def choose(self, steps: list[str], alone: bool) -> None:
        self._client.call("path.choose", steps=steps, alone=alone)

    def scale(self, scale: float) -> None:
        self._client.call("path.scale", scale=scale)

    def seek(self, t: float) -> None:
        self._client.call("seek", t=t)

    def pause(self, on: bool) -> dict[str, bool]:
        """Stop where it is, or go on from there."""
        return self._client.call("pause", on=on)

    def use(self, machine: str | None) -> dict[str, Any]:
        """Hear an Elektron machine instead of the patch's own sound, or that again."""
        return self._client.call("machine.use", name=machine)

    def go(self, scene: str) -> None:
        self._client.call("scene.go", name=scene)

    def edit(self, what: str, **asked: Any) -> dict[str, Any]:
        """Swap or drop a module, or one of the other ``edit.*`` methods."""
        return self._client.call(f"edit.{what}", **asked)

    def blackout(self) -> None:
        """Turn the output black, or bring it back. The pictures of the page go on."""
        self._client.call("blackout")

    def presets(self) -> list[str]:
        return [preset["name"] for preset in self._client.call("preset.list")]

    def save_preset(self, name: str) -> None:
        self._client.call("preset.save", name=name)

    def load_preset(self, name: str, morph_s: float) -> dict[str, Any]:
        return self._client.call("preset.load", name=name, morph_s=morph_s)

    def settings(self) -> dict[str, Any]:
        """What the settings show that does not come with the frames."""
        listed = self._client.call("midi.list")
        midi = {**self._client.call("midi.inputs"), "mappings": listed["mappings"]}
        return {"midi": midi, "version": running_version()}

    def listen_to(self, wanted: str) -> dict[str, Any]:
        """Hear these MIDI inputs: ``all``, ``none`` or those with a part of a name."""
        return self._client.call("midi.inputs", wanted=wanted)

    def learn(self, target: dict[str, Any]) -> None:
        """Bind the next MIDI control that moves to *target*: a ``key``, or an ``action`` with its ``args``."""
        self._client.call("midi.learn", **target)

    def cancel_learning(self) -> None:
        self._client.call("midi.cancel")

    def unmap(self, target: dict[str, Any]) -> None:
        self._client.call("midi.unmap", **target)

    # -- What the show says ----------------------------------------------------

    def _follow(self) -> None:
        for event in self._client.events():
            if event.name == "path.changed":
                self._take_path(event.data)
            else:
                with self._changed:
                    if event.name == "status":
                        self._status |= event.data
                        if "paused" in event.data:
                            self._turns += 1
                            self._changed.notify_all()
                    else:
                        self._number += 1
                        before, self._frame = self._frame, event.data
                        if before is None or any(before[part] != self._frame[part] for part in ("version", "chosen")):
                            self._sheets.clear()
                        self._sheets |= {name: (self._number, sheet) for name, sheet in self._frame["sheets"].items()}
                        sound = (event.data.get("inputs") or {}).get("sound")
                        if self._heard and sound:
                            self._heard.add(event.data["t"], sound["level"])
                        self._changed.notify_all()
        with self._changed:
            self._changed.notify_all()

    def _take_path(self, path: dict[str, Any]) -> None:
        nodes = fold([Step.from_dict(step) for step in path["steps"]])
        version = PathVersion(path["version"], path["patch"], path["steps"], nodes, path["aspect"])
        try:
            scenes = [scene["name"] for scene in self._client.call("scene.list")]
        except ObliqueError:  # it has just ended
            scenes = []
        audio = path["audio"] or ""
        with self._changed:
            self._paths[version.id] = version
            self._paths.move_to_end(version.id)
            while len(self._paths) > _KEPT:
                self._paths.popitem(last=False)
            self._trails, self._scenes = path["trails"], scenes
            if audio != self._audio or path["live_audio"] != (self._heard is not None):
                self._sounds += 1
            if not path["live_audio"]:
                self._heard = None
            elif self._heard is None:
                self._heard = Heard()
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


@cache
def running_version() -> str:
    """The version of Oblique, and in a checkout the commit with its date."""
    words = [version("oblique")]
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists():
        command = ["git", "-C", str(root), "log", "-1", "--format=%h of %cs"]
        try:
            words.append(subprocess.run(command, capture_output=True, text=True, timeout=5, check=True).stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass  # no git, or a checkout without commits
    return ", ".join(words)


def listen_to(audio: BaseAudioInput | None) -> dict[str, Any]:
    """Loudness and kicks of *audio*, for the line along the bottom of the page. This moves its head."""
    length = None if audio is None or audio.is_live else getattr(audio.source, "length", None)
    if not length:
        return {"duration": WITHOUT_AUDIO_S, "levels": [], "kicks": []}
    duration = min(LISTENED_S, length / audio.timeline.samplerate)
    heard = analyse_audio(audio, list(np.arange(0.0, duration, 0.25)), duration)
    levels = [round(float(level), 3) for level in heard.rms(0.0, duration, LEVELS)]
    return {"duration": duration, "levels": levels, "kicks": [round(kick, 3) for kick in heard.kicks]}
