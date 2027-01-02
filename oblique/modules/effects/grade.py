"""The finishing step: linear light in, a display-ready picture out."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamBool,
    ParamFloat,
    ParamStr,
    ParamTexture,
    Uniforms,
)

TONEMAPS = ("none", "aces", "reinhard")  # in the order of the shader's u_tonemap


def grain_frame(t: float) -> int:
    """The film frame at *t*: grain changes 24 times a second, and repeats after 512 frames."""
    return int(t * 24.0 + 1e-6) % 512


@dataclass
class GradeParams(BaseAVParams):
    """Parameters of the grade."""

    input_texture: ParamTexture = field(metadata={"description": "Linear light."})
    exposure: ParamFloat = param(0.0, min=-8.0, max=8.0, unit="stops", doc="Brightness before the tone map.")
    contrast: ParamFloat = param(1.0, min=0.25, max=3.0, doc="Contrast around mid grey. Black stays black.")
    saturation: ParamFloat = param(1.0, min=0.0, max=2.0, doc="Colour strength. 0 is grey.")
    tonemap: ParamStr = field(
        default="aces",
        metadata={
            "enum_values": ["aces", "reinhard", "none"],
            "description": "How light above 1 is brought into range: filmic, plain roll-off, or cut off.",
        },
    )
    fringe: ParamFloat = param(0.15, min=0.0, max=2.0, doc="Colour fringing towards the edges.")
    vignette: ParamFloat = param(0.35, min=0.0, max=1.0, doc="How much the corners darken.")
    grain: ParamFloat = param(0.2, min=0.0, max=2.0, doc="Film grain in the lit parts.")
    dither: ParamBool = param(True, min=0, max=1, doc="Noise of one 8-bit step, which prevents banding.")


class GradeUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_exposure: float
    u_contrast: float
    u_saturation: float
    u_tonemap: int
    u_fringe: float
    u_vignette: float
    u_grain: float
    u_dither: float
    u_grain_frame: float
    u_dither_frame: float


@oblique_module(
    category="effects",
    description="Finishing step: exposure, contrast, tone map, lens effects and dither, from linear light to sRGB.",
    tags=["color-grade", "tonemap", "clean"],
    cost_hint="low",
    output="display",
    example='source.finish(exposure=0.5, saturation=0.9)  # or .to(GradeModule, tonemap="reinhard")',
)
class GradeModule(BaseAVModule[GradeParams, GradeUniforms]):
    """Turns linear light into a finished sRGB frame. Use it last in a chain."""

    metadata = {"name": "GradeModule", "description": "Linear to display.", "parameters": GradeParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/grade-module.frag"
    expects_linear = True

    def __init__(self, params: GradeParams) -> None:
        if isinstance(params.tonemap, str):
            _tonemap_index(params.tonemap)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "grade"

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # Fringing samples between pixels, so the source must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> GradeUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_exposure": self.value("exposure"),
            "u_contrast": max(self.value("contrast"), 0.01),
            "u_saturation": self.value("saturation"),
            "u_tonemap": _tonemap_index(self._resolve_param(self.params.tonemap)),
            "u_fringe": self.value("fringe"),
            "u_vignette": self.value("vignette"),
            "u_grain": self.value("grain"),
            "u_dither": float(self.value("dither")),
            "u_grain_frame": grain_frame(t),
            "u_dither_frame": int(t * 60.0 + 1e-6) % 64,
        }


def _tonemap_index(name: str) -> int:
    if name not in TONEMAPS:
        raise ValueError(f"Unknown tonemap '{name}'. Use one of: aces, reinhard, none.")
    return TONEMAPS.index(name)
