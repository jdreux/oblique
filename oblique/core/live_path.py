"""The light path of a patch that runs: every module's picture out of every frame.

:class:`LivePath` is the runner's ``observer``. While a frame is open it draws each module's picture small
into a few shared textures, the sheets, and asks the graphics card for a copy of them. The copy is picked
up before the next frame, by :meth:`LivePath.collect`, so that nobody waits for the card.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import moderngl
import numpy as np

from oblique.core import renderer
from oblique.core.edits import wired
from oblique.core.errors import as_oblique_error, format_error
from oblique.core.frame import GearTime, current_frame
from oblique.core.inputs_view import as_number
from oblique.core.light_path import PathReader, Step
from oblique.core.light_path_layout import fold
from oblique.core.logger import debug, error
from oblique.core.registry import output_of
from oblique.core.targets import Target, TargetPool
from oblique.modules.core.base_av_module import BaseAVModule

NODE_WIDTH = 320
MEMBER_WIDTH = 160
PREVIEW_WIDTH = 180
SOURCE_WIDTH = 480  # that a preview is drawn at if nothing feeds it
CHOSEN_WIDTH = 1280
ALONE_WIDTH = 3840  # at most; it is never larger than it was drawn
SMALL_EVERY = 2  # frames between two copies of the small pictures; the chosen one is in every frame
_SHADER = "shaders/tile.frag"
_NOTHING = np.zeros((1, 1, 3), np.uint8)


@dataclass
class Sheet:
    """Pictures of one size in rows, each made of one step's picture or of several laid over each other."""

    cell: tuple[int, int]
    columns: int
    cells: list[list[int]]  # places in the list of steps

    @property
    def size(self) -> tuple[int, int]:
        return self.cell[0] * self.columns, self.cell[1] * math.ceil(len(self.cells) / self.columns)


@dataclass
class PathFrame:
    """What the page needs of one frame."""

    version: int  # of the path it belongs to
    index: int
    t: float
    chosen: list[str]
    values: dict[str, float | None]  # of the chosen step, by the name of the param
    features: dict[str, float | None]  # of the sound, that the patch read
    audio_time: float
    gear: GearTime | None
    sheets: dict[str, tuple[Sheet, bytes]] = field(default_factory=dict)  # RGBA rows, the top one first


class LivePath(PathReader):
    """Reads and copies the frames that are drawn inside :meth:`frame`.

    ``version`` goes up each time the path itself is another: its modules, links or what moves them.
    ``chosen`` names the steps to copy large: one, or all those of a stack. The last one if it is empty.
    With ``alone`` nothing else is copied.
    """

    def __init__(self, ctx: moderngl.Context, pool: TargetPool) -> None:
        super().__init__(at=-math.inf, listen=math.inf)
        self.version = 0
        self.chosen: list[str] = []
        self.alone = False
        self._ctx = ctx
        self._pool = pool
        self._read_now: list[tuple[BaseAVModule, Step]] = []
        self._develop: dict[int, bool] = {}  # by uid
        self._key: Any = None  # what the path was read from
        self._told: Any = None  # the path as it was last given out
        self._aspect = 16 / 9
        self._targets: dict[str, tuple[Target, moderngl.Buffer]] = {}
        self._waiting: tuple[PathFrame, dict[str, Sheet]] | None = None
        self._failed = False
        self._features: dict[str, Any] = {}  # as they were read last
        self._offered: list[BaseAVModule] = []
        self._turn = 0  # of them, to be drawn next
        self._dull: set[int] = set()  # those that cannot be drawn, by uid

    @contextmanager
    def frame(self) -> Iterator[None]:
        """Read the frame drawn inside the block. A failure of the copying is logged once and harms nothing."""
        self._textures.clear()
        self._features.clear()
        self._results.clear()
        self._scopes.clear()
        with self.reading():
            yield
            if self._failed:
                return
            try:
                self._copy()
            except Exception as exc:
                self._failed = True
                error(f"The light path stops: {format_error(as_oblique_error(exc))}")
        if self._offered and self._waiting is not None and not self.alone:
            self._draw_offered()

    def end(self, module: BaseAVModule, texture: moderngl.Texture | None) -> None:
        self._scopes.pop()
        if texture is not None:
            before = self._textures.get(module.uid)  # it may be drawn at several sizes
            if before is None or before.width < texture.width:
                self._textures[module.uid] = texture

    def _hear(self, feature: str, value: Any) -> None:
        super()._hear(feature, value)
        self._features[feature] = value

    def _still(self, uid: int, develop: bool) -> np.ndarray:
        self._develop[uid] = develop
        return _NOTHING

    # -- The path --------------------------------------------------------------

    @property
    def steps(self) -> list[Step]:
        return [step for _, step in self._read_now]

    def to_dict(self) -> dict[str, Any] | None:
        """The path as JSON data, or ``None`` before the first frame. The values are those of when it was read."""
        if not self._read_now:
            return None
        trails = [step.name for module, step in self._read_now if self._pool.keeps_history(module.uid)]
        return {
            "version": self.version,
            "aspect": self._aspect,
            "steps": [step.to_dict() for step in self.steps],
            "trails": trails,
        }

    def _read_again(self) -> None:
        """Bring the steps up to date if other modules were drawn, or more was heard or seen to move."""
        links = tuple(dict.fromkeys((parent.uid if parent else 0, module.uid) for parent, module in self._feeds))
        heard = sum(map(len, self._heard.values()))
        key = links, heard, sum(map(len, self._bound.values())), len(self._changed)
        if key == self._key:
            return
        self._key = key
        self._read_now = self._read()
        if not self._read_now:
            return
        texture = self._textures[self._read_now[-1][0].uid]
        self._aspect = texture.width / texture.height
        drawn = {module.uid for _, module in self._feeds}
        self._heard = {place: names for place, names in self._heard.items() if place[0] in drawn}
        self._bound = {uid: names for uid, names in self._bound.items() if uid in drawn}
        self._numbers = {place: value for place, value in self._numbers.items() if place[0] in drawn}
        self._changed = {place for place in self._changed if place[0] in drawn}
        self._develop = {uid: develop for uid, develop in self._develop.items() if uid in drawn}
        told = [_without_values(step.to_dict()) for step in self.steps], self._aspect
        if told != self._told:
            self._told = told
            self.version += 1

    # -- The pictures ----------------------------------------------------------

    def _copy(self) -> None:
        self._read_again()
        if not self._read_now:
            return
        frame = current_frame()
        numbers = {step.name: index for index, step in enumerate(self.steps)}
        chosen = [name for name in self.chosen if name in numbers] or [self.steps[-1].name]
        values: dict[str, float | None] = {}
        if len(chosen) == 1:
            values = {value.name: value.value for value in self._values(self._read_now[numbers[chosen[0]]][0])}
        sheets = self._plan([numbers[name] for name in chosen])
        if self.alone or (frame.index % SMALL_EVERY and "path" in self._targets):
            sheets = {"chosen": sheets["chosen"]}
        for name, sheet in sheets.items():
            self._draw(name, sheet)
        features = {name: as_number(name, value, frame.audio_time) for name, value in self._features.items()}
        about = self.version, frame.index, frame.t, chosen, values, features, frame.audio_time, frame.gear
        self._waiting = PathFrame(*about), sheets

    def _plan(self, chosen: list[int]) -> dict[str, Sheet]:
        steps = self.steps
        number = {step.name: index for index, step in enumerate(steps)}
        nodes = fold(steps)
        sheets = {"path": self._sheet(NODE_WIDTH, [[number[step.name] for step in node.shown] for node in nodes])}
        if self.chosen:  # the stack that was chosen, or that holds the one that was
            members = [[number[step.name] for step in node.steps] for node in nodes]
            place = next((index for index, inside in enumerate(members) if chosen[-1] in inside), 0)
            if len(members[place]) > 1:
                sheets["members"] = self._sheet(MEMBER_WIDTH, [[index] for index in members[place]])
            if len(chosen) > 1:
                whole = members[place] == chosen
                chosen = [number[step.name] for step in nodes[place].shown] if whole else chosen[-1:]
        sheets["chosen"] = self._sheet(ALONE_WIDTH if self.alone else CHOSEN_WIDTH, [chosen])
        return sheets

    def offer(self, modules: list[BaseAVModule]) -> None:
        """Draw *modules* too, which are no part of the patch, one in each frame. Call it between two frames."""
        if modules is self._offered or not (modules or self._offered):
            return
        for module in self._offered:
            self._pool.release_persistent_of(module.uid)
        if "choices" in self._targets:
            self._release("choices")
        if self._waiting is not None:
            self._waiting[1].pop("choices", None)
        self._offered, self._turn, self._dull = modules, 0, set()

    def _draw_offered(self) -> None:
        """Draw the next one into the sheet ``choices``, where the pictures of the others are still there."""
        ctx, previous = self._ctx, self._ctx.fbo
        frame, sheets = self._waiting
        cell = (PREVIEW_WIDTH, max(1, round(PREVIEW_WIDTH / self._aspect)))
        columns = math.ceil(math.sqrt(len(self._offered)))
        sheet = Sheet(cell, columns, [[index] for index in range(len(self._offered))])
        fresh = "choices" not in self._targets
        target, buffer = self._target("choices", sheet.size)
        self._turn = (self._turn + 1) % len(self._offered)
        module = self._offered[self._turn]
        if module.uid in self._dull and not fresh:
            return
        try:
            if fresh:
                target.fbo.clear(0.0, 0.0, 0.0, 1.0)
            width, height = self._textures[self._read_now[-1][0].uid].size  # what feeds it was drawn so
            if not wired(module):
                width, height = min(width, SOURCE_WIDTH), max(1, round(min(width, SOURCE_WIDTH) / self._aspect))
            texture = module.render_texture(ctx, width, height, frame.t)
            target.fbo.use()
            row, column = divmod(self._turn, columns)
            ctx.viewport = (column * cell[0], row * cell[1], *cell)
            develop = int(output_of(type(module)) == "linear")
            uniforms = {"u_texture": texture, "u_size": cell, "u_develop": develop}
            renderer.render_fullscreen_quad(ctx, _SHADER, uniforms)
            target.texture.read_into(buffer)
            sheets["choices"] = sheet
        except Exception as exc:
            self._dull.add(module.uid)
            debug(f"'{type(module).__name__}' cannot be shown as a choice: {exc}")
        finally:
            if previous is None:
                ctx.fbo = None
            else:
                previous.use()

    def _sheet(self, width: int, cells: list[list[int]]) -> Sheet:
        width = min(width, max(1, self._texture_of(cells[-1][-1]).width))
        return Sheet((width, max(1, round(width / self._aspect))), math.ceil(math.sqrt(len(cells))), cells)

    def _texture_of(self, step: int) -> moderngl.Texture:
        return self._textures[self._read_now[step][0].uid]

    def _draw(self, name: str, sheet: Sheet) -> None:
        """Draw *sheet* and have it copied to where :meth:`collect` finds it."""
        ctx = self._ctx
        target, buffer = self._target(name, sheet.size)
        previous = ctx.fbo
        width, height = sheet.cell
        try:
            target.fbo.use()
            ctx.viewport = (0, 0, *sheet.size)
            ctx.clear(0.0, 0.0, 0.0, 1.0)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            ctx.blend_equation = moderngl.MAX
            for index, steps in enumerate(sheet.cells):
                row, column = divmod(index, sheet.columns)
                ctx.viewport = (column * width, row * height, width, height)
                for step in steps:
                    develop = int(self._develop[self._read_now[step][0].uid])
                    uniforms = {"u_texture": self._texture_of(step), "u_size": sheet.cell, "u_develop": develop}
                    renderer.render_fullscreen_quad(ctx, _SHADER, uniforms)
        finally:
            ctx.blend_equation = moderngl.FUNC_ADD
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)
            if previous is None:
                ctx.fbo = None
            else:
                previous.use()
        target.texture.read_into(buffer)

    def _target(self, name: str, size: tuple[int, int]) -> tuple[Target, moderngl.Buffer]:
        kept = self._targets.get(name)
        if kept is None or kept[0].texture.size != size:
            if kept is not None:
                self._release(name)
            target = self._pool.create(*size, "rgba8", moderngl.LINEAR)
            kept = self._targets[name] = target, self._ctx.buffer(reserve=size[0] * size[1] * 4, dynamic=True)
        return kept

    def collect(self) -> PathFrame | None:
        """The last frame with its pictures, once. Call it before the next one is drawn."""
        if self._waiting is None:
            return None
        (frame, sheets), self._waiting = self._waiting, None
        for name, sheet in sheets.items():
            frame.sheets[name] = sheet, self._targets[name][1].read()
        return frame

    def release(self) -> None:
        """Free the sheets."""
        self.offer([])
        self._waiting = None
        for name in list(self._targets):
            self._release(name)

    def _release(self, name: str) -> None:
        target, buffer = self._targets.pop(name)
        self._pool.release(target)
        buffer.release()


def _without_values(step: dict[str, Any]) -> dict[str, Any]:
    values: Sequence[dict[str, Any]] = step["values"]
    return {**step, "values": [{**value, "value": None} for value in values]}
