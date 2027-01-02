"""A patch as the pictures its modules make: which module feeds which, and what the sound moves.

:class:`PathReader` reads this while the patch draws, for :func:`~oblique.modules.core.base_av_module.watched_by`.
Everything is taken inside the frame: a module drawn once more afterwards would advance its trails.
:mod:`oblique.core.light_path_picture` draws the result.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import moderngl
import numpy as np
from PIL import Image

from oblique.core.frame import current_frame
from oblique.core.listening import reporting_reads
from oblique.core.registry import output_of
from oblique.core.targets import read_pixels
from oblique.modules.core.base_av_module import BaseAVModule, record_feeds, texture_fields, watched_by

STILL_WIDTH = 640  # stills are kept at most this wide, unless asked for wider

Feeds = list[tuple[BaseAVModule | None, BaseAVModule]]


@dataclasses.dataclass
class Link:
    """A module whose picture goes into another."""

    source: str
    field: str | None  # the param it goes into, or None if the module made it for itself


@dataclasses.dataclass
class Sound:
    """What moves with the sound."""

    field: str | None  # the param, or None if the module listens by itself
    features: list[str]  # such as kick or spectrum


@dataclasses.dataclass
class Value:
    """A number of a module, as it was in the frame."""

    name: str  # the param, with .x or .y for a pair
    value: float | None  # None if the patch works it out and the module did not ask for it
    min: float
    max: float
    kind: str  # float, int or bool
    unit: str
    doc: str
    bound: bool  # the patch works it out for every frame


@dataclasses.dataclass
class Step:
    """One module of the path."""

    name: str
    module: str  # its class
    output: str | None  # "linear" or "display", or None if not known
    inputs: list[Link]
    empty_inputs: list[str]  # params that take a picture and have none
    sound: list[Sound]
    moves: list[str]  # params that change for a reason that was not seen
    values: list[Value]
    still: np.ndarray = dataclasses.field(repr=False)  # ``(H, W, 3)`` bytes, ready to show

    def to_dict(self) -> dict[str, Any]:
        """Everything but the still, as JSON data."""
        parts = {field.name: getattr(self, field.name) for field in dataclasses.fields(self) if field.name != "still"}
        for name in ("inputs", "sound", "values"):
            parts[name] = [dataclasses.asdict(part) for part in parts[name]]
        return parts

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        """A step from what :meth:`to_dict` gave, with a black still."""
        kinds = {"inputs": Link, "sound": Sound, "values": Value}
        parts = {
            name: [kinds[name](**part) for part in value] if name in kinds else value for name, value in data.items()
        }
        return cls(**parts, still=np.zeros((1, 1, 3), np.uint8))


@dataclasses.dataclass
class LightPath:
    """The steps of a frame. Each comes after everything that feeds it, and the picture is last."""

    steps: list[Step]

    def step(self, name: str) -> Step | None:
        return next((step for step in self.steps if step.name == name), None)


class PathReader:
    """Reads the path of the frame at *at*, and what the sound moves in the *listen* seconds before it."""

    def __init__(self, at: float, listen: float = 1.0, still_width: int = STILL_WIDTH) -> None:
        self._still_width = still_width
        self._at = at - 1e-6
        self._from = at - listen - 1e-6
        self._textures: dict[int, Any] = {}  # by uid: what end() keeps of each picture of the frame at `at`
        self._scopes: list[tuple[int, str | None]] = []  # who reads now: module uid and param
        self._heard: dict[tuple[int, str | None], dict[str, None]] = {}
        self._bound: dict[int, dict[str, None]] = {}  # params that were worked out, by uid
        self._numbers: dict[tuple[int, str], Any] = {}
        self._changed: set[tuple[int, str]] = set()
        self._results: dict[tuple[int, int], Any] = {}  # by module uid and id of the param
        self._feeds: Feeds = []
        self._frame: int | None = None

    @contextmanager
    def reading(self) -> Iterator[None]:
        """Watch the frames drawn inside the block."""
        with watched_by(self), reporting_reads(self._hear), record_feeds() as feeds:
            self._feeds = feeds
            yield

    # What the modules report

    def begin(self, module: BaseAVModule) -> None:
        self._scopes.append((module.uid, None))
        frame = current_frame()
        if frame.index != self._frame:
            self._frame = frame.index
            self._feeds[:-1] = []  # keep only the frame being drawn
        if frame.t < self._from:
            return
        for field in dataclasses.fields(module.params):
            value = getattr(module.params, field.name)
            if isinstance(value, (int, float, tuple)) and not isinstance(value, bool):
                key = (module.uid, field.name)
                if self._numbers.setdefault(key, value) != value:
                    self._changed.add(key)

    def end(self, module: BaseAVModule, texture: moderngl.Texture | None) -> None:
        self._scopes.pop()
        if texture is None or current_frame().t < self._at:
            return
        before = self._textures.get(module.uid)  # it may be drawn at several sizes
        if before is None or before.shape[1] < min(texture.width, self._still_width):
            self._textures[module.uid] = _shrink(read_pixels(texture)[::-1, :, :3], self._still_width)

    def resolve(self, module: BaseAVModule, param: Any, value: Callable[[], Any]) -> Any:
        field = _field_of(module, param)
        if field is not None:
            self._bound.setdefault(module.uid, {})[field] = None
        self._scopes.append((module.uid, field))
        try:
            result = self._results[module.uid, id(param)] = value()
            return result
        finally:
            self._scopes.pop()

    def _hear(self, feature: str, value: Any) -> None:
        if self._scopes and current_frame().t >= self._from:
            self._heard.setdefault(self._scopes[-1], {})[feature] = None

    # The result

    def path(self) -> LightPath:
        """The path of the frame that was read."""
        return LightPath([step for _, step in self._read()])

    def _read(self) -> list[tuple[BaseAVModule, Step]]:
        """Each module of the path with its step."""
        feeds = [(parent, module) for parent, module in self._feeds if module.uid in self._textures]
        if not feeds:
            return []
        light = drawn_light(feeds)
        root = [module for parent, module in feeds if parent is None][-1]
        order = _inputs_first(root, feeds)
        names: dict[int, str] = {}
        for module in order:
            name, count = module.name, 1
            while name in names.values():  # modules built during the frame are not named apart
                count += 1
                name = f"{module.name}_{count}"
            names[module.uid] = name
        return [(module, self._step(module, module is root, light, names, feeds)) for module in order]

    def _step(
        self,
        module: BaseAVModule,
        last: bool,
        light: Callable[[BaseAVModule], str | None],
        names: dict[int, str],
        feeds: Feeds,
    ) -> Step:
        output, uid = light(module), module.uid
        sources = {source.uid: source for parent, source in feeds if parent is module}
        inputs = [Link(names[source.uid], _field_of(module, source)) for source in sources.values()]
        order = [field.name for field in dataclasses.fields(module.params)]
        inputs.sort(key=lambda link: order.index(link.field) if link.field in order else len(order))
        heard = {field: list(features) for (owner, field), features in self._heard.items() if owner == uid}
        moving = [*self._bound.get(uid, {}), *(field for owner, field in self._changed if owner == uid)]
        return Step(
            name=names[uid],
            module=type(module).__name__,
            output=output,
            inputs=inputs,
            empty_inputs=[name for name in texture_fields(type(module.params)) if getattr(module.params, name) is None],
            sound=[Sound(field, heard[field]) for field in sorted(heard, key=lambda f: order.index(f) if f else -1)],
            moves=sorted({field for field in moving if field not in heard}, key=order.index),
            values=self._values(module),
            still=self._still(uid, develop=not last and output != "display"),
        )

    def _still(self, uid: int, develop: bool) -> np.ndarray:
        return to_bytes(self._textures[uid], develop)

    def _values(self, module: BaseAVModule) -> list[Value]:
        values = []
        for field, entries in (module.param_entries or {}).items():
            own = getattr(module.params, field)
            pair = len(entries) > 1
            for index, entry in enumerate(entries):
                part = own[index] if pair and isinstance(own, (tuple, list)) else own
                number = self._results.get((module.uid, id(part))) if entry.bound else part
                if pair and number is not None and np.ndim(number):  # one function for both
                    number = number[index]
                if number is not None:
                    number = float(entry.overlay(number))
                about = (entry.min, entry.max, entry.kind, entry.unit, entry.doc, entry.bound)
                values.append(Value(entry.name, number, *about))
        return values


def drawn_light(feeds: Feeds) -> Callable[[BaseAVModule], str | None]:
    """A function that says what a module of *feeds* draws, ``"linear"`` or ``"display"`` (docs/colour.md).

    For a module that passes light through, that is what its inputs draw.
    """
    inputs: dict[int, list[BaseAVModule]] = {}
    for parent, module in feeds:
        if parent is not None:
            inputs.setdefault(id(parent), []).append(module)

    def light(module: BaseAVModule) -> str | None:
        if not module.passes_light:
            return output_of(type(module))
        seen = {light(source) for source in inputs.get(id(module), [])}
        return "display" if "display" in seen else "linear" if "linear" in seen else None

    return light


def to_bytes(pixels: np.ndarray, develop: bool) -> np.ndarray:
    """*pixels* as bytes to show. *develop* puts linear light through the curve of ``tonemap_aces`` first."""
    pixels = np.clip(np.nan_to_num(pixels, posinf=1e4), 0.0, 1e4)
    if develop:
        curve = pixels * (2.51 * pixels + 0.03) / (pixels * (2.43 * pixels + 0.59) + 0.14)
        pixels = np.where(curve > 0.0031308, 1.055 * np.maximum(curve, 1e-9) ** (1 / 2.4) - 0.055, curve * 12.92)
    return (np.clip(pixels, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def _shrink(pixels: np.ndarray, most: int) -> np.ndarray:
    height, width = pixels.shape[:2]
    if width <= most:
        return pixels.copy()
    size = (most, max(1, round(height * most / width)))
    channels = [Image.fromarray(np.ascontiguousarray(pixels[:, :, c], dtype=np.float32)) for c in range(3)]
    return np.stack([np.asarray(c.resize(size, Image.Resampling.BOX)) for c in channels], axis=2)


def _field_of(module: BaseAVModule, value: Any) -> str | None:
    """The param of *module* that is *value*, or holds it in a list."""
    for field in dataclasses.fields(module.params):
        own = getattr(module.params, field.name)
        if own is value or (isinstance(own, (list, tuple)) and any(item is value for item in own)):
            return field.name
    return None


def _inputs_first(root: BaseAVModule, feeds: Feeds) -> list[BaseAVModule]:
    order: dict[int, BaseAVModule] = {}

    def visit(module: BaseAVModule) -> None:
        if module.uid not in order:
            for parent, source in feeds:
                if parent is module:
                    visit(source)
            order[module.uid] = module

    visit(root)
    return list(order.values())
