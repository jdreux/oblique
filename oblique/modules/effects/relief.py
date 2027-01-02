"""Raking light over a picture, as if its brightness were height: smoke turns to silk, a pattern to stone."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamTexture,
    TexturePass,
    Uniforms,
)

_HEIGHT_SHADER = "modules/effects/shaders/relief-height.frag"


@dataclass
class ReliefParams(BaseAVParams):
    """Parameters of the surface and its lamp."""

    input_texture: ParamTexture = field(metadata={"description": "Brightness is height: black is the ground."})
    lamp: tuple[ParamFloat, ParamFloat] = param(
        (-0.7, 0.5), min=-3.0, max=3.0, doc="Where the lamp hangs, right and up from the middle, in frame heights."
    )
    lamp_height: ParamFloat = param(
        0.35, min=0.02, max=4.0, doc="Of the lamp over the surface. Low rakes, and draws out every ridge."
    )
    reach: ParamFloat = param(1.0, min=0.05, max=20.0, doc="How far its light carries before it is lost in the dark.")
    depth: ParamFloat = param(0.08, min=0.0, max=1.0, doc="Height of white above black, in frame heights.")
    round_px: ParamFloat = param(
        4.0, min=0.0, max=60.0, unit="px", doc="Rounds the edges, on a frame 900 high. Hard shapes need more."
    )
    gloss: ParamFloat = param(0.45, min=0.0, max=1.0, doc="From chalk to wet stone.")
    shadow: ParamFloat = param(0.8, min=0.0, max=1.0, doc="Depth of the shadows that the ridges throw.")
    ground: ParamFloat = param(1.0, min=0.0, max=1.0, doc="Light on what is black in the input. 0 keeps it black.")
    keep: ParamFloat = param(0.0, min=0.0, max=1.0, doc="How much of the picture's own light and colour stays.")
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness of the lamp.")


class ReliefUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_height: TexturePass
    u_lamp: tuple[float, float]
    u_lamp_height: float
    u_reach: float
    u_depth: float
    u_gloss: float
    u_shadow: float
    u_ground: float
    u_keep: float
    u_intensity: float


@oblique_module(
    category="effects",
    description="Lights a picture as a surface whose height is its brightness, with one lamp, cast shadows and gloss.",
    tags=["lighting", "material", "depth", "3d"],
    cost_hint="medium",
    output="linear",
    example="field.to(ReliefModule, lamp=(-0.8, 0.4), lamp_height=0.2, gloss=0.7).finish()",
)
class ReliefModule(BaseAVModule[ReliefParams, ReliefUniforms]):
    """One lamp near the surface, so that light falls off across the frame and leaves the rest dark."""

    metadata = {"name": "ReliefModule", "description": "Raking light.", "parameters": ReliefParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/relief.frag"
    expects_linear = True

    def __init__(self, params: ReliefParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "relief"
        across = TexturePass(_HEIGHT_SHADER, {"u_axis": (1.0, 0.0), "u_first": 1.0}, filter=moderngl.LINEAR)
        across.name = "round_x"
        self._height = TexturePass(
            _HEIGHT_SHADER,
            {"u_input_texture": across, "u_axis": (0.0, 1.0), "u_first": 0.0},
            name="round_y",
            filter=moderngl.LINEAR,
        )

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> ReliefUniforms:
        rounding = max(self.value("round_px"), 0.0) / 900.0
        for blur in (self._height, self._height.uniforms["u_input_texture"]):
            blur.uniforms["u_round"] = rounding
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_height": self._height,
            "u_lamp": self.value("lamp"),
            "u_lamp_height": max(self.value("lamp_height"), 0.01),
            "u_reach": max(self.value("reach"), 0.01),
            "u_depth": max(self.value("depth"), 0.0),
            "u_gloss": min(max(self.value("gloss"), 0.0), 1.0),
            "u_shadow": min(max(self.value("shadow"), 0.0), 1.0),
            "u_ground": min(max(self.value("ground"), 0.0), 1.0),
            "u_keep": min(max(self.value("keep"), 0.0), 1.0),
            "u_intensity": max(self.value("intensity"), 0.0),
        }
