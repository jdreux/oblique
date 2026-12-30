"""Wave fronts that set out on every hit and light what they pass."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamFloatList,
    ParamTexture,
    Uniforms,
)

_MAX_FRONTS = 8
_NEVER = 99.0


def padded_ages(ages: Sequence[float] | None) -> list[float]:
    """*ages* as the eight numbers the shaders take: the first eight, then hits long gone."""
    found = [float(age) for age in (ages or ())][:_MAX_FRONTS]
    return found + [_NEVER] * (_MAX_FRONTS - len(found))


@dataclass
class FrontsParams(BaseAVParams):
    """Parameters of the fronts."""

    input_texture: ParamTexture | None = field(
        default=None, metadata={"description": "What the fronts light. They are drawn on black when not given."}
    )
    distance_texture: ParamTexture | None = field(
        default=None,
        metadata={
            "description": "How far each place is from the start: white is one frame height. Fronts then follow "
            "its forms. Without it they are circles about `center`."
        },
    )
    ages: ParamFloatList = field(
        default_factory=list,
        metadata={"description": "Seconds since each front set out, at most 8, such as `lambda: score.kicks`."},
    )
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-2.0, max=2.0, doc="Where they set out, right and up from the middle, in frame heights."
    )
    speed: ParamFloat = param(0.9, min=0.0, max=10.0, unit="1/s", doc="Frame heights a front travels in a second.")
    width_px: ParamFloat = param(14.0, min=0.5, max=400.0, unit="px", doc="Thickness of a front, on a frame 900 high.")
    tail: ParamFloat = param(0.12, min=0.0, max=2.0, doc="How far light lingers behind it, in frame heights.")
    fade: ParamFloat = param(1.2, min=0.0, max=10.0, unit="1/s", doc="Rate at which a front dies as it travels.")
    rest: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Share of the input that shows without a front.")
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness of a new front in linear light.")


class FrontsUniforms(Uniforms, total=True):
    u_input_texture: moderngl.Texture
    u_distance_texture: moderngl.Texture
    u_has_input: bool
    u_has_distance: bool
    u_ages: list[float]
    u_center: tuple[float, float]
    u_speed: float
    u_width: float
    u_tail: float
    u_fade: float
    u_rest: float
    u_intensity: float


@oblique_module(
    category="effects",
    description="Fronts of light that set out on each hit, spread, and show the input only where they pass.",
    tags=["rhythmic", "audio-reactive", "reveal", "waves"],
    cost_hint="low",
    output="linear",
    example="score = Score(features)\nstone.to(FrontsModule, ages=lambda: score.kicks, tail=0.3, rest=0.03).finish()",
)
class FrontsModule(BaseAVModule[FrontsParams, FrontsUniforms]):
    """A kick starts something that goes on travelling, where a pulse would only swell and shrink."""

    metadata = {"name": "FrontsModule", "description": "Wave fronts.", "parameters": FrontsParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/fronts.frag"
    expects_linear = True

    def __init__(self, params: FrontsParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "fronts"
        self._nothing: moderngl.Texture | None = None

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> FrontsUniforms:
        source, distance = self.params.input_texture, self.params.distance_texture
        if self._nothing is None and (source is None or distance is None):
            self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self._nothing if source is None else source,
            "u_distance_texture": self._nothing if distance is None else distance,
            "u_has_input": source is not None,
            "u_has_distance": distance is not None,
            "u_ages": padded_ages(self._resolve_param(self.params.ages)),
            "u_center": self.value("center"),
            "u_speed": max(self.value("speed"), 0.0),
            "u_width": max(self.value("width_px"), 0.1) / 900.0,
            "u_tail": max(self.value("tail"), 0.0),
            "u_fade": max(self.value("fade"), 0.0),
            "u_rest": max(self.value("rest"), 0.0),
            "u_intensity": max(self.value("intensity"), 0.0),
        }
