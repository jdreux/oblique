"""Warp a picture by noise, by a second picture, or by ripples."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamStr,
    ParamTexture,
    Uniforms,
)

MODES = ("noise", "map", "radial")  # in the order of the shader's u_mode


@dataclass
class DisplaceParams(BaseAVParams):
    """Parameters of the warp."""

    input_texture: ParamTexture = field(metadata={"description": "The picture to warp."})
    map_texture: ParamTexture | None = field(
        default=None,
        metadata={
            "description": "For mode map: red shifts right, green up, 1 by `amount`; black stays, negative goes back."
        },
    )
    mode: ParamStr = field(
        default="noise",
        metadata={"enum_values": list(MODES), "description": "What shifts the picture."},
    )
    amount: ParamFloat = param(0.025, min=-0.5, max=0.5, doc="Largest shift, as a share of the frame height.")
    scale: ParamFloat = param(2.0, min=0.1, max=40.0, doc="Noise swirls or ripples per frame height.")
    speed: ParamFloat = param(0.2, min=-4.0, max=4.0, doc="How fast noise and ripples move.")


class DisplaceUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_map_texture: moderngl.Texture
    u_time: float
    u_mode: int
    u_amount: float
    u_scale: float
    u_speed: float


@oblique_module(
    category="effects",
    description="Warps its input by drifting noise, by a map texture or by ripples. Edges are mirrored.",
    tags=["warp", "distortion", "fluid"],
    cost_hint="low",
    output="linear",
    example='source.to(DisplaceModule, mode="radial", amount=0.02, scale=8.0).finish()',
)
class DisplaceModule(BaseAVModule[DisplaceParams, DisplaceUniforms]):
    """Shifts each pixel of the input. Outside the frame the input is mirrored."""

    metadata = {"name": "DisplaceModule", "description": "Warp.", "parameters": DisplaceParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/displace.frag"
    expects_linear = True

    def __init__(self, params: DisplaceParams) -> None:
        if isinstance(params.mode, str):
            _mode_index(params.mode)  # fail when the patch is built, not at the first frame
            if params.mode == "map" and params.map_texture is None:
                raise ValueError("DisplaceModule with mode='map' needs a map_texture.")
        super().__init__(params)
        self.texture_pass.name = "displace"
        self._nothing: moderngl.Texture | None = None

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # Shifted reads fall between pixels, so the inputs must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> DisplaceUniforms:
        warp_map = self.params.map_texture
        if warp_map is None:
            if self._nothing is None:
                self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
            warp_map = self._nothing
        elif callable(warp_map):
            warp_map = warp_map()
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_map_texture": warp_map,
            "u_time": t,
            "u_mode": _mode_index(self._resolve_param(self.params.mode)),
            "u_amount": self.value("amount"),
            "u_scale": self.value("scale"),
            "u_speed": self.value("speed"),
        }


def _mode_index(name: str) -> int:
    if name not in MODES:
        raise ValueError(f"Unknown mode '{name}'. Use one of: {', '.join(MODES)}.")
    return MODES.index(name)
