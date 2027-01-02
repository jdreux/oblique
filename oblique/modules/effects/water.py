"""Black water under a picture, which mirrors it, moves, and takes the kicks as rings."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamFloatList,
    ParamTexture,
    Uniforms,
)
from oblique.modules.effects.fronts import padded_ages


@dataclass
class WaterParams(BaseAVParams):
    """Parameters of the water."""

    input_texture: ParamTexture = field(metadata={"description": "What stands over the water."})
    drops: ParamFloatList | None = field(
        default=None,
        metadata={"description": "Seconds since each drop fell, at most 8, such as `lambda: score.kicks`."},
    )
    horizon: ParamFloat = param(
        -0.15, min=-0.5, max=0.5, doc="Where the water begins, up from the middle, in frame heights."
    )
    swell: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Height of the waves. 0 is a mirror.")
    scale: ParamFloat = param(1.0, min=0.1, max=8.0, doc="How small and many the waves are.")
    speed: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Speed of the waves.")
    mirror: ParamFloat = param(
        0.35, min=0.0, max=1.0, doc="How much is mirrored close to the viewer. Far away it is always most of it."
    )
    ripple: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Height of the rings that the drops send out.")
    drop_at: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 5.0), min=-40.0, max=40.0, doc="Where drops fall: right, and away from the viewer, in eye heights."
    )


class WaterUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_ages: list[float]
    u_horizon: float
    u_swell: float
    u_scale: float
    u_phase: float
    u_mirror: float
    u_ripple: float
    u_drop_at: tuple[float, float]


@oblique_module(
    category="effects",
    description="Puts black water under a picture: it mirrors it, breaks it up in waves, and rings spread from drops.",
    tags=["reflection", "fluid", "depth", "rhythmic"],
    cost_hint="low",
    output="linear",
    example="score = Score(features)\nsource.to(WaterModule, drops=lambda: score.kicks, horizon=-0.1).finish()",
)
class WaterModule(BaseAVModule[WaterParams, WaterUniforms]):
    """Mirrors what is above ``horizon`` in the plane below it. What the input has below the horizon is hidden."""

    metadata = {"name": "WaterModule", "description": "Black water.", "parameters": WaterParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/water.frag"
    expects_linear = True

    def __init__(self, params: WaterParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "water"

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> WaterUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_ages": padded_ages(self._resolve_param(self.params.drops)),
            "u_horizon": self.value("horizon"),
            "u_swell": max(self.value("swell"), 0.0),
            "u_scale": max(self.value("scale"), 0.01),
            "u_phase": self.phase("speed", t),
            "u_mirror": min(max(self.value("mirror"), 0.0), 1.0),
            "u_ripple": max(self.value("ripple"), 0.0),
            "u_drop_at": self.value("drop_at"),
        }
