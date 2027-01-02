"""Thin, antialiased light drawn from signed distances: rings, lines, grids, dots and polygons."""

from __future__ import annotations

from dataclasses import dataclass, field

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamStr,
    Uniforms,
)

SHAPES = ("ring", "line", "grid", "dot", "polygon")  # in the order of the shader's u_shape
_MAX_COUNT = 64


@dataclass
class ShapesParams(BaseAVParams):
    """Parameters of the shapes. Lengths are fractions of the frame height."""

    shape: ParamStr = field(
        default="ring",
        metadata={
            "enum_values": list(SHAPES),
            "description": "ring: concentric circles. line: parallel lines. grid: square cells. "
            "dot: a count by count lattice. polygon: nested regular polygons.",
        },
    )
    count: ParamInt = param(
        5,
        min=1,
        max=_MAX_COUNT,
        doc="Copies: rings, lines or polygons; grid cells or dots along each side.",
    )
    radius: ParamFloat = param(
        0.4,
        min=0.0,
        max=2.0,
        doc="Radius of the outermost ring or polygon, or half the length of a line. Not used by grid and dot.",
    )
    spread: ParamFloat = param(
        0.06,
        min=0.0,
        max=1.0,
        doc="Step between copies: inward for ring and polygon, else the spacing of lines, cells or dots.",
    )
    thickness_px: ParamFloat = param(
        2.0,
        min=0.0,
        max=100.0,
        unit="px",
        doc="Stroke width on a frame 900 pixels high; it scales with the frame. A dot is four strokes wide.",
    )
    rotation: ParamFloat = param(
        0.0,
        min=-360.0,
        max=360.0,
        unit="degrees",
        doc="line, grid, dot: turns the whole figure. polygon: each one in turns this much further than "
        "the one outside it, a twist. ring: no effect.",
    )
    glow: ParamFloat = param(0.3, min=0.0, max=1.0, doc="Reach of a tight halo, which ends in true black.")
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness in linear light. Above 1 blooms.")
    sides: ParamInt = param(6, min=3, max=16, doc="Sides of a polygon.")
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0),
        min=-2.0,
        max=2.0,
        doc="Where the figure sits, right and up from the middle of the frame, in frame heights.",
    )
    fill: ParamFloat = param(
        0.0, min=0.0, max=1.0, doc="ring and polygon: light inside the outline. At 1 it is a solid body, or a matte."
    )


class ShapesUniforms(Uniforms, total=True):
    u_shape: int
    u_count: int
    u_radius: float
    u_spread: float
    u_half_width: float
    u_rotation: float
    u_glow: float
    u_intensity: float
    u_sides: int
    u_center: tuple[float, float]
    u_fill: float


@oblique_module(
    category="generative",
    description="Thin, precise rings, lines, grids, dot lattices and nested polygons on true black, "
    "in linear white light. Colour it with PaletteModule.",
    tags=["geometric", "minimal", "generator", "clean"],
    cost_hint="low",
    output="linear",
    example='ShapesModule(ShapesParams(width=width, height=height, shape="polygon", count=12, spread=0.03, '
    "rotation=lambda: 4 * features.energy)).finish()",
)
class ShapesModule(BaseAVModule[ShapesParams, ShapesUniforms]):
    """Draws copies of one shape in white light on black. Every number may be a function."""

    metadata = {
        "name": "ShapesModule",
        "description": "Antialiased signed distance shapes.",
        "parameters": ShapesParams.__annotations__,
    }
    frag_shader_path = "modules/generative/shaders/shapes.frag"

    def __init__(self, params: ShapesParams) -> None:
        if isinstance(params.shape, str):
            _shape_index(params.shape)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "shapes"

    def prepare_uniforms(self, t: float) -> ShapesUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_shape": _shape_index(self._resolve_param(self.params.shape)),
            "u_count": min(max(round(self.value("count")), 0), _MAX_COUNT),
            "u_radius": max(self.value("radius"), 0.0),
            "u_spread": max(self.value("spread"), 0.0),
            "u_half_width": max(self.value("thickness_px"), 0.0) / 900.0 / 2.0,
            "u_rotation": self.value("rotation"),
            "u_glow": min(max(self.value("glow"), 0.0), 1.0),
            "u_intensity": max(self.value("intensity"), 0.0),
            "u_sides": min(max(round(self.value("sides")), 3), 16),
            "u_center": self.value("center"),
            "u_fill": min(max(self.value("fill"), 0.0), 1.0),
        }


def _shape_index(name: str) -> int:
    if name not in SHAPES:
        raise ValueError(f"Unknown shape '{name}'. Use one of: {', '.join(SHAPES)}.")
    return SHAPES.index(name)
