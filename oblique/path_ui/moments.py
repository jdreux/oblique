"""Moments of a patch that is not running, drawn one at a time when the page asks for them."""

from __future__ import annotations

import dataclasses
import io
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image

from oblique.core.contact_sheet import analyse_audio
from oblique.core.errors import ObliqueError, as_oblique_error
from oblique.core.light_path import LightPath, PathReader
from oblique.core.light_path_layout import Node, fold, lay_out, sound_lines
from oblique.toolkit.session import open_renderer, session

if TYPE_CHECKING:
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

KEPT = 12  # moments, so that going back to one takes no time
LISTENED_S = 600.0  # of the track, from its start
WITHOUT_AUDIO_S = 60.0  # length of the time line then
LEVELS = 600  # points of the loudness curve
TEXT_LINE = 18  # height of a line of words on the page
_QUALITY = 88


class _Dropped(Exception):
    """Another moment was asked for."""


@dataclass
class Moment:
    """One drawn, or to be drawn."""

    id: int
    t: float
    scene: str | None
    state: str = "waiting"  # then drawing, and done, failed or dropped
    done: int = 0  # frames
    total: int = 0
    error: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[Node] = field(default_factory=list)  # without their pixels
    aspect: float = 16 / 9
    stills: list[bytes] = field(default_factory=list)  # by step, as JPEG
    faces: list[bytes] = field(default_factory=list)  # by node

    def progress(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in ("id", "t", "scene", "state", "done", "total", "error")}

    def to_dict(self) -> dict[str, Any]:
        """What the page gets: how far it is, and once it is done, everything but the pictures."""
        if self.state != "done":
            return self.progress()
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
        return {**self.progress(), "steps": self.steps, "nodes": nodes}

    def layout(self, width: float) -> dict[str, Any]:
        """Where everything goes on a page with *width* pixels for the path."""
        return dataclasses.asdict(lay_out(self.nodes, self.aspect, width=width, text_line=TEXT_LINE))


class Moments:
    """Draws what :meth:`ask` was asked for, in :meth:`run`. Only the newest request counts."""

    live = False

    def __init__(self, patch: str, *, width: int, height: int, audio: str, seed: int = 0, **options: Any) -> None:
        self.patch = patch
        self._size = {"width": width, "height": height}
        self._options = {"audio": audio, "seed": seed, **options}
        self._changed = threading.Condition()
        self._moments: OrderedDict[int, Moment] = OrderedDict()
        self._wanted: Moment | None = None
        self._stopped = False
        self._next = 1
        # What the page shows around the path. The track is None until it has been listened to.
        self._about: dict[str, Any] = {
            "patch": patch,
            "live": False,
            "scenes": [],
            "initial_scene": None,
            "track": None,
        }

    # From any thread

    def about(self) -> dict[str, Any]:
        with self._changed:
            return dict(self._about)

    def ask(self, t: float, scene: str | None = None, *, again: bool = False) -> Moment:
        """Have the moment at *t* drawn, unless it is kept. *again* reads the files of the patch anew."""
        with self._changed:
            if again:
                self._moments.clear()
            for moment in self._moments.values():
                if (moment.t, moment.scene) == (t, scene) and moment.state in ("waiting", "drawing", "done"):
                    self._moments.move_to_end(moment.id)
                    if moment.state == "done":
                        self._wanted = None  # what was asked for before is no longer looked at
                        return moment
                    if moment is self._wanted:
                        return moment
            moment = Moment(self._next, t, scene)
            self._next += 1
            self._moments[moment.id] = moment
            if self._wanted is not None and self._wanted.state == "waiting":
                self._wanted.state = "dropped"
            self._wanted = moment
            while len(self._moments) > KEPT:
                self._moments.popitem(last=False)
            self._changed.notify_all()
            return moment

    def get(self, number: int) -> Moment | None:
        with self._changed:
            return self._moments.get(number)

    def stop(self) -> None:
        with self._changed:
            self._stopped = True
            self._changed.notify_all()

    # On the thread that owns the graphics context

    def run(self) -> None:
        """Draw until :meth:`stop`."""
        with session():
            while True:
                with self._changed:
                    while not self._stopped and not self._waiting():
                        if self._about["track"] is None and self._moments:
                            break
                        self._changed.wait(0.5)  # wakes now and then, so that Ctrl-C is seen
                    if self._stopped:
                        return
                    moment = self._waiting()
                if moment is not None:
                    self._draw(moment)
                else:
                    self._listen()

    def _waiting(self) -> Moment | None:
        return self._wanted if self._wanted is not None and self._wanted.state == "waiting" else None

    def _draw(self, moment: Moment) -> None:
        def progress(done: int, total: int) -> None:
            if self._stopped or self._wanted is not moment:
                raise _Dropped
            moment.done, moment.total = done, total

        moment.state = "drawing"
        try:
            with open_renderer(
                self.patch, **self._size, **self._options, warmup=moment.t, scene=moment.scene
            ) as renderer:
                scenes = renderer.patch.scenes
                with self._changed:
                    self._about |= {"scenes": list(scenes or {}), "initial_scene": renderer.patch.initial}
                reader = PathReader(moment.t, still_width=self._size["width"])
                with reader.reading():
                    renderer.render_single(moment.t, progress=progress)
                _fill(moment, reader.path())
            moment.state = "done"
        except _Dropped:
            moment.state = "dropped"
        except Exception as exc:  # shown on the page, which goes on
            moment.error = as_oblique_error(exc).to_dict()
            moment.state = "failed"

    def _listen(self) -> None:
        try:
            with open_renderer(self.patch, **self._size, **self._options) as renderer:
                track = listen_to(renderer.patch.audio_output)
        except ObliqueError:
            track = listen_to(None)  # the moment that failed for the same reason says why
        with self._changed:
            self._about["track"] = track


def listen_to(audio: BaseAudioInput | None) -> dict[str, Any]:
    """Loudness and kicks of *audio*, for the line along the bottom of the page. This moves its head."""
    length = None if audio is None or audio.is_live else getattr(audio.source, "length", None)
    if not length:
        return {"duration": WITHOUT_AUDIO_S, "levels": [], "kicks": []}
    duration = min(LISTENED_S, length / audio.timeline.samplerate)
    heard = analyse_audio(audio, list(np.arange(0.0, duration, 0.25)), duration)
    levels = [round(float(level), 3) for level in heard.rms(0.0, duration, LEVELS)]
    return {"duration": duration, "levels": levels, "kicks": [round(kick, 3) for kick in heard.kicks]}


def _fill(moment: Moment, path: LightPath) -> None:
    """Keep *path* in *moment*, with its pictures packed: a large patch has over 100."""
    if not path.steps:
        raise ObliqueError("PATCH_TICK_FAILED", "The patch drew no module.", "Return a module from tick.")
    nodes = fold(path.steps)
    height, width = path.steps[-1].still.shape[:2]
    moment.aspect = width / height
    moment.stills = [_jpeg(step.still) for step in path.steps]
    number = {id(step): index for index, step in enumerate(path.steps)}
    moment.faces = [
        moment.stills[number[id(node.steps[0])]] if len(node.steps) == 1 else _jpeg(node.still) for node in nodes
    ]
    moment.steps = [step.to_dict() for step in path.steps]
    blank = np.zeros((1, 1, 3), np.uint8)
    for step in path.steps:
        step.still = blank
    moment.nodes = nodes


def _jpeg(still: np.ndarray) -> bytes:
    packed = io.BytesIO()
    Image.fromarray(still).save(packed, "JPEG", quality=_QUALITY)
    return packed.getvalue()
