"""Point a camera at a flat picture: what to look at, where to put it, how close."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms


@dataclass
class FramingParams(BaseAVParams):
    """Parameters of the framing. Places are right and up from the middle, in frame heights."""

    input_texture: ParamTexture = field(metadata={"description": "The picture to frame."})
    look_at: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-2.0, max=2.0, doc="The place in the input that the camera holds on to."
    )
    place: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-2.0, max=2.0, doc="Where that place appears in the frame. Off the middle leaves tension."
    )
    zoom: ParamFloat = param(1.0, min=0.05, max=16.0, doc="Above 1 is closer, below 1 further away.")
    angle: ParamFloat = param(0.0, min=-360.0, max=360.0, unit="deg", doc="Turn of the picture, anticlockwise.")
    detail: ParamFloat = param(
        1.0,
        min=1.0,
        max=3.0,
        doc="Draws the input this many times larger, so it stays fine when zoomed in. Costs its square; keep it fixed.",
    )


class FramingUniforms(Uniforms, total=True):
    u_input_texture: moderngl.Texture
    u_look_at: tuple[float, float]
    u_place: tuple[float, float]
    u_zoom: float
    u_detail: float
    u_angle: float


@oblique_module(
    category="composition",
    description="Frames its input like a camera: what to look at, where it sits, how close. Black outside.",
    tags=["transform", "camera", "clean"],
    cost_hint="low",
    output="linear",
    example="source.to(FramingModule, look_at=(0.2, 0.1), place=(-0.4, 0.0), zoom=lambda: 1.5 + 0.1 * features.kick)",
)
class FramingModule(BaseAVModule[FramingParams, FramingUniforms]):
    """Keeps ``look_at`` at ``place`` whatever the zoom and the turn, and stays sharp when it moves closer."""

    metadata = {"name": "FramingModule", "description": "Camera.", "parameters": FramingParams.__annotations__}
    frag_shader_path = "modules/composition/shaders/framing.frag"
    passes_light = True

    def __init__(self, params: FramingParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "framing"
        self._input: moderngl.Texture | None = None  # of the frame being drawn
        self._detail = 1.0

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def _render(self, ctx, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        detail = min(max(self.value("detail"), 1.0), 3.0)
        size = (round(width * detail), round(height * detail))
        self._input = self._resolve_texture_param(self.params.input_texture, ctx, *size, t, moderngl.LINEAR)
        self._detail = detail
        return super()._render(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> FramingUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self._input,
            "u_detail": self._detail,
            "u_look_at": self.value("look_at"),
            "u_place": self.value("place"),
            "u_zoom": max(self.value("zoom"), 0.01),
            "u_angle": self.value("angle"),
        }
