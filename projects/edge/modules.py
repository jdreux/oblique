"""The modules that only Edge has: the light beside a line, the print in points, and the cut along the line."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import moderngl

from oblique.core.params import param
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamTexture,
    Uniforms,
)
from oblique.modules.core.units import frame_units

DRAW = ("light", "far", "side")


@dataclass
class LineParams(BaseAVParams):
    """Where the line is, and how the light falls from it."""

    draw: str = field(
        default="light",
        metadata={"description": "light: what falls from the line. far: the distance from it. side: 0.5 on it."},
    )
    angle: ParamFloat = param(58.0, min=-360.0, max=360.0, unit="deg", doc="Slant. The light is on the right of it.")
    offset: ParamFloat = param(0.0, min=-2.0, max=2.0, doc="Shift towards the light, in frame heights.")
    reach: ParamFloat = param(0.11, min=0.005, max=3.0, doc="Distance in which the light falls to a third.")
    length: ParamFloat = param(0.85, min=0.05, max=10.0, doc="Distance along the line in which it does the same.")
    level: ParamFloat = param(1.0, min=0.0, max=2.0, doc="Brightness at the line.")


class LineUniforms(Uniforms, total=True):
    u_draw: int
    u_angle: float
    u_offset: float
    u_reach: float
    u_length: float
    u_level: float


class LineModule(BaseAVModule[LineParams, LineUniforms]):
    """One slanted line, as numbers: its light, the distance from it, or which side a place is on."""

    metadata = {"name": "LineModule", "description": "The light beside a slanted line.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "light.frag")
    texture_format = "rgba32f"  # the distance has more steps than a half float

    def prepare_uniforms(self, t: float) -> LineUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_draw": DRAW.index(self.params.draw),
            "u_angle": math.radians(self.value("angle")),
            "u_offset": self.value("offset"),
            "u_reach": max(self.value("reach"), 0.001),
            "u_length": max(self.value("length"), 0.001),
            "u_level": self.value("level"),
        }


@dataclass
class PointsParams(BaseAVParams):
    """How the points are printed."""

    input_texture: ParamTexture = field(metadata={"description": "The picture that is printed: brighter is denser."})
    size: ParamInt = param(4, min=1, max=40, doc="Side of a point, in pixels of a frame 1080 high.")
    speed: ParamFloat = param(0.0, min=-400.0, max=400.0, doc="Points a second that the rows run to the right.")
    streak: ParamInt = param(0, min=0, max=100000, doc="Which rows are struck. Bind it to the count of a hit.")
    strike: ParamFloat = param(0.0, min=0.0, max=20.0, doc="How much denser those rows are.")


class PointsUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_input_texture: BaseAVModule
    u_size: int
    u_run: float
    u_streak: int
    u_strike: float


class PointsModule(BaseAVModule[PointsParams, PointsUniforms]):
    """Prints a picture in points, each on or off. It goes where BitsModule, FiguresModule and RatioModule go."""

    metadata = {"name": "PointsModule", "description": "A picture in points.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "points.frag")
    texture_format = "rgba8"

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> PointsUniforms:
        size = self._resolve_resolution()
        return {
            "u_resolution": size,
            "u_frame": frame_units(*size),
            "u_input_texture": self.params.input_texture,
            "u_size": max(int(self.value("size")), 1),
            "u_run": self.phase("speed", t),
            "u_streak": int(self.value("streak")) % 4096,
            "u_strike": max(self.value("strike"), 0.0),
        }


STRINGS = 12


def peaks(spectrum: Sequence[float], level: float = 1.0) -> list[tuple[float, float]]:
    """The strongest notes of a spectrum, low to high: where each lies, from 0 to 1, and how strong it is."""
    found = []
    for k in range(1, len(spectrum) - 1):
        before, here, after = spectrum[k - 1 : k + 2]
        if here > 0.2 and here > before and here >= after:
            lean = 0.5 * (before - after) / min(before - 2.0 * here + after, -1e-6)  # the top lies between two bands
            found.append(((k + 0.5 + lean) / len(spectrum), (here - 0.2) / 0.8 * level))
    return sorted(sorted(found, key=lambda note: -note[1])[:STRINGS])


@dataclass
class CutParams(BaseAVParams):
    """Where the cut is, what it cuts, and what stands on its dark side."""

    input_texture: ParamTexture = field(metadata={"description": "The print on the lit side of the line."})
    second: ParamTexture | None = field(
        default=None, metadata={"description": "With this and the next two there are four lines side by side."}
    )
    third: ParamTexture | None = field(default=None, metadata={"description": "The third print."})
    fourth: ParamTexture | None = field(default=None, metadata={"description": "The fourth print."})
    notes: Callable[[], list[tuple[float, float]]] | None = field(
        default=None, metadata={"description": "The strings: where each stands, from 0 to 1, and how strong it is."}
    )
    angle: ParamFloat = param(58.0, min=-360.0, max=360.0, unit="deg", doc="Slant of the line.")
    offset: ParamFloat = param(0.0, min=-2.0, max=2.0, doc="Shift towards the light, in frame heights.")
    line: ParamFloat = param(3.5, min=0.0, max=40.0, unit="px", doc="Width of the line, on a frame 1080 high.")
    breaks: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Share of the blocks along the line that change sides.")
    pattern: ParamInt = param(0, min=0, max=100000, doc="Which blocks those are.")
    string: ParamFloat = param(7.0, min=0.0, max=40.0, unit="px", doc="Width of the strongest string, as line.")
    reach: ParamFloat = param(1.0, min=0.0, max=2.0, doc="How far the highest string stands from the line.")
    swing: ParamFloat = param(2.5, min=0.0, max=20.0, unit="Hz", doc="How fast the strings swing.")


class CutUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_second: BaseAVModule
    u_third: BaseAVModule
    u_fourth: BaseAVModule
    u_bands: int
    u_angle: float
    u_offset: float
    u_width: float
    u_breaks: float
    u_pattern: int
    u_places: list[float]
    u_widths: list[float]
    u_swing: float


class CutModule(BaseAVModule[CutParams, CutUniforms]):
    """All of the cut in one pass, as four mattes one over the other cost more than the prints they cut."""

    metadata = {"name": "CutModule", "description": "Prints cut along a line.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "cut.frag")
    texture_format = "rgba8"

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> CutUniforms:
        first, others = self.params.input_texture, (self.params.second, self.params.third, self.params.fourth)
        notes = (self.params.notes() if self.params.notes else [])[:STRINGS]
        notes += [(0.0, 0.0)] * (STRINGS - len(notes))
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": first,
            "u_second": others[0] or first,
            "u_third": others[1] or first,
            "u_fourth": others[2] or first,
            "u_bands": 4 if all(others) else 1,
            "u_angle": math.radians(self.value("angle")),
            "u_offset": self.value("offset"),
            "u_width": self.value("line") / 1080.0,
            "u_breaks": self.value("breaks"),
            "u_pattern": int(self.value("pattern")) % 65536,
            "u_places": [place * self.value("reach") for place, _ in notes],
            "u_widths": [strength * self.value("string") / 1080.0 for _, strength in notes],
            "u_swing": self.phase("swing", t),
        }
