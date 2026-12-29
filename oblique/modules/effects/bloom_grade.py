"""Finishing pass: bloom, lens fringing, filmic tone map, vignette and grain."""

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

_DOWN_SHADER = "modules/effects/shaders/bloom-down.frag"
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
    u_time: float
    u_input_texture: BaseAVModule
    u_exposure: float
    u_bloom: float
    u_fringe: float
    u_grain: float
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
)
class BloomGradeModule(BaseAVModule[BloomGradeParams, BloomGradeUniforms]):
    """Turns a linear HDR source into a finished frame. Use it last in a chain."""

    metadata = {
        "name": "BloomGradeModule",
        "description": "Bloom, lens fringing, tone map, vignette and grain.",
        "parameters": BloomGradeParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/bloom-grade.frag"

    def __init__(self, params: BloomGradeParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "grade"
        # Each level halves the one above it, so a wide glow costs a fraction of one full pass.
        # Levels read the level above through inherited uniforms. Nesting them as TexturePass
        # inputs instead would re-render every level above, once per parent size.
        self._levels = [
            TexturePass(
                frag_shader_path=_DOWN_SHADER,
                name=f"bloom{i}",
                filter=moderngl.LINEAR,
                uniforms={"u_level": i},
            )
            for i in range(_LEVELS)
        ]

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # Fringing and bloom sample between pixels, so the source must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> BloomGradeUniforms:
        width, height = self._resolve_resolution()
        for i, level in enumerate(self._levels):
            level.width = max(1, width >> (i + 1))
            level.height = max(1, height >> (i + 1))
        return {
            "u_resolution": (width, height),
            "u_time": t,
            "u_input_texture": self.params.input_texture,
            "u_exposure": self._resolve_param(self.params.exposure),
            "u_bloom": self._resolve_param(self.params.bloom),
            "u_fringe": self._resolve_param(self.params.fringe),
            "u_grain": self._resolve_param(self.params.grain),
            "u_bloom0": self._levels[0],
            "u_bloom1": self._levels[1],
            "u_bloom2": self._levels[2],
            "u_bloom3": self._levels[3],
            "u_bloom4": self._levels[4],
        }
