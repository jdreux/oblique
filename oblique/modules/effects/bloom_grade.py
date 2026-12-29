"""Finishing pass: BloomModule and GradeModule in one, with its own fixed values."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamTexture,
    TexturePass,
    Uniforms,
)
from oblique.modules.effects.bloom import bloom_passes, size_passes
from oblique.modules.effects.grade import grain_frame

_LEVELS = 5


@dataclass
class BloomGradeParams(BaseAVParams):
    """Parameters for the finishing pass."""

    input_texture: ParamTexture = field(metadata={"description": "Linear HDR source."})
    exposure: ParamFloat = field(
        default=1.0, metadata={"min": 0.0, "max": 4.0, "description": "Gain before tone mapping. 0 is blackout."}
    )
    bloom: ParamFloat = field(default=0.6, metadata={"min": 0.0, "max": 2.0, "description": "Strength of the glow."})
    fringe: ParamFloat = field(
        default=0.35, metadata={"min": 0.0, "max": 2.0, "description": "Colour fringing towards the edges."}
    )
    grain: ParamFloat = field(
        default=0.5, metadata={"min": 0.0, "max": 2.0, "description": "Film grain. Also hides banding on projectors."}
    )


class BloomGradeUniforms(Uniforms, total=True):
    u_source: BaseAVModule
    u_exposure: float
    u_bloom: float
    u_fringe: float
    u_grain: float
    u_grain_frame: float
    u_bloom0: TexturePass
    u_bloom1: TexturePass
    u_bloom2: TexturePass
    u_bloom3: TexturePass
    u_bloom4: TexturePass


@oblique_module(
    category="effects",
    description="Finishing pass with wide bloom, lens fringing, filmic tone map, vignette and grain.",
    tags=["bloom", "color-grade", "clean"],
    cost_hint="low",
    output="display",
)
class BloomGradeModule(BaseAVModule[BloomGradeParams, BloomGradeUniforms]):
    """Turns a linear HDR source into a finished frame. Use it last in a chain."""

    metadata = {
        "name": "BloomGradeModule",
        "description": "Bloom, lens fringing, tone map, vignette and grain.",
        "parameters": BloomGradeParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/bloom-grade.frag"
    expects_linear = True

    def __init__(self, params: BloomGradeParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "grade"
        # Unlike BloomModule, the pyramid follows the frame size, which is the look this module has had
        self._levels = bloom_passes(_LEVELS)

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # Fringing and bloom sample between pixels, so the source must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> BloomGradeUniforms:
        width, height = self._resolve_resolution()
        size_passes(self._levels, max(1, width >> 1), max(1, height >> 1))
        return {
            "u_resolution": (width, height),
            "u_source": self.params.input_texture,
            "u_exposure": self.value("exposure"),
            "u_bloom": self.value("bloom"),
            "u_fringe": self.value("fringe"),
            "u_grain": self.value("grain"),
            "u_grain_frame": grain_frame(t),
            "u_bloom0": self._levels[0],
            "u_bloom1": self._levels[1],
            "u_bloom2": self._levels[2],
            "u_bloom3": self._levels[3],
            "u_bloom4": self._levels[4],
        }
