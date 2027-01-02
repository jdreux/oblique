"""Show one picture through the brightness of another: hiding, revealing and cutting out."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamBool,
    ParamFloat,
    ParamTexture,
    Uniforms,
)


@dataclass
class MatteParams(BaseAVParams):
    """Parameters of the matte."""

    input_texture: ParamTexture = field(metadata={"description": "The picture that shows where the matte is bright."})
    matte_texture: ParamTexture | None = field(
        default=None, metadata={"description": "Its brightness decides. Without it the picture is cut by its own."}
    )
    under_texture: ParamTexture | None = field(
        default=None, metadata={"description": "What shows where the matte is dark. Black when not given."}
    )
    level: ParamFloat = param(
        0.5, min=0.0, max=1.0, doc="Brightness, as the eye sees it, at which the matte opens. Move it to wipe."
    )
    feather: ParamFloat = param(0.05, min=0.0, max=1.0, doc="Width of the crossing, in brightness. 0 is a clean cut.")
    invert: ParamBool = param(False, min=0, max=1, doc="Show the picture where the matte is dark instead.")
    amount: ParamFloat = param(1.0, min=0.0, max=1.0, doc="0 shows only what is under, 1 the whole effect.")
    edge: ParamFloat = param(0.0, min=0.0, max=8.0, doc="Light along the cut, like a membrane or a burning edge.")
    edge_px: ParamFloat = param(3.0, min=0.5, max=60.0, unit="px", doc="Width of that light on a frame 900 high.")


class MatteUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_matte_texture: moderngl.Texture
    u_under_texture: moderngl.Texture
    u_level: float
    u_feather: float
    u_invert: float
    u_amount: float
    u_edge: float
    u_edge_width: float


@oblique_module(
    category="composition",
    description="Shows the input where a matte is bright and another picture, or black, where it is dark, "
    "with an optional line of light along the cut.",
    tags=["composite", "mask", "clean"],
    cost_hint="low",
    output="linear",
    example="lit.to(MatteModule, matte_texture=cloud, under_texture=lines, level=lambda: 1 - features.energy).finish()",
)
class MatteModule(BaseAVModule[MatteParams, MatteUniforms]):
    """Unlike a blend with MULTIPLY it needs no opaque black, and what it hides is gone."""

    metadata = {"name": "MatteModule", "description": "Matte.", "parameters": MatteParams.__annotations__}
    frag_shader_path = "modules/composition/shaders/matte.frag"
    passes_light = True

    def __init__(self, params: MatteParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "matte"
        self._nothing: moderngl.Texture | None = None

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> MatteUniforms:
        matte, under = self.params.matte_texture, self.params.under_texture
        if under is None:
            if self._nothing is None:
                self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
            under = self._nothing
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_matte_texture": self.params.input_texture if matte is None else matte,
            "u_under_texture": under,
            "u_level": self.value("level"),
            "u_feather": max(self.value("feather"), 0.0),
            "u_invert": float(self.value("invert")),
            "u_amount": min(max(self.value("amount"), 0.0), 1.0),
            "u_edge": max(self.value("edge"), 0.0),
            "u_edge_width": max(self.value("edge_px"), 0.1) / 900.0,
        }
