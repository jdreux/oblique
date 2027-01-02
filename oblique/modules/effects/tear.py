"""Tear a picture into slabs that slip sideways, and hold each break for as long as the hit lasts."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamTexture,
    Uniforms,
)


@dataclass
class TearParams(BaseAVParams):
    """Parameters of the tear."""

    input_texture: ParamTexture = field(metadata={"description": "The picture to tear."})
    amount: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Furthest slip, in frame heights. 0 is whole.")
    pattern: ParamInt = param(
        0, min=0, max=100000, doc="Which break this is. Bind it to `kick_count`, so each hit breaks elsewhere."
    )
    bands: ParamFloat = param(14.0, min=1.0, max=200.0, doc="Slabs in the height of the frame, of uneven thickness.")
    share: ParamFloat = param(0.35, min=0.0, max=1.0, doc="How many of the slabs slip.")
    length: ParamFloat = param(1.0, min=0.0, max=1.0, doc="1 slips whole slabs, less only a piece of each.")
    split: ParamFloat = param(
        0.0, min=0.0, max=0.2, doc="How far red and blue part where it is torn, in frame heights."
    )
    angle: ParamFloat = param(0.0, min=-360.0, max=360.0, unit="deg", doc="Direction of the slip, anticlockwise.")


class TearUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_amount: float
    u_pattern: float
    u_bands: float
    u_share: float
    u_length: float
    u_split: float
    u_angle: float


@oblique_module(
    category="effects",
    description="Slips slabs of the picture sideways, a new break for every hit, with clean edges and split colours.",
    tags=["fragmented", "rhythmic", "distortion"],
    cost_hint="low",
    output="linear",
    example="source.to(TearModule, amount=lambda: 0.2 * features.kick, pattern=lambda: features.kick_count)",
)
class TearModule(BaseAVModule[TearParams, TearUniforms]):
    """What slips in from outside the frame is black."""

    metadata = {"name": "TearModule", "description": "Tear.", "parameters": TearParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/tear.frag"
    passes_light = True

    def __init__(self, params: TearParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "tear"

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> TearUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_amount": max(self.value("amount"), 0.0),
            "u_pattern": float(round(self.value("pattern")) % 4096),
            "u_bands": max(self.value("bands"), 1.0),
            "u_share": min(max(self.value("share"), 0.0), 1.0),
            "u_length": min(max(self.value("length"), 0.0), 1.0),
            "u_split": max(self.value("split"), 0.0),
            "u_angle": self.value("angle"),
        }
