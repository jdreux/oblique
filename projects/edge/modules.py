"""The two modules that only Edge has: the light beside a line, and the print in points."""

from __future__ import annotations

import math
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
