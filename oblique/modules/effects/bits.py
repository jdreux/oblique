"""Write the brightness of a picture out in binary: hard black and white rows, a bit in each."""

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
    ParamInt,
    ParamTexture,
    Uniforms,
)
from oblique.modules.core.units import frame_units


@dataclass
class BitsParams(BaseAVParams):
    """Parameters of the bits."""

    input_texture: ParamTexture = field(
        metadata={"description": "The picture that is read along one line in each half of a strip."}
    )
    depth: ParamInt = param(12, min=1, max=16, doc="Rows of bits, from the coarsest by the middle to the finest.")
    strips: ParamInt = param(
        1, min=1, max=64, doc="How many times the rows are repeated down the frame, each reading its own line."
    )
    column: ParamInt = param(1, min=1, max=240, doc="Width of a number, in pixels of a frame 1080 high.")
    taper: ParamFloat = param(0.88, min=0.3, max=1.0, doc="Height of a row over that of its inner neighbour.")
    gap: ParamFloat = param(2.0, min=0.0, max=40.0, doc="Black between rows, in pixels of a frame 1080 high.")
    gain: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness that is written for the same picture.")
    signed: ParamBool = param(
        False, min=0, max=1, doc="Read what is darker than black too, and give the sign the inner row. For a waveform."
    )


class BitsUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_input_texture: BaseAVModule
    u_depth: int
    u_strips: int
    u_column: int
    u_taper: float
    u_gap: int
    u_gain: float
    u_signed: int


@oblique_module(
    category="effects",
    description="Writes a picture out in binary: each column is a number, each row one of its bits, "
    "mirrored about a middle line. Smooth slopes become clean bars.",
    tags=["data", "precise", "barcode", "monochrome", "geometric"],
    cost_hint="low",
    output="display",
    example="waveform.to(BitsModule, signed=True)  # or any picture: source.to(BitsModule, depth=6, strips=8)",
)
class BitsModule(BaseAVModule[BitsParams, BitsUniforms]):
    """Every pixel is black or white from 720 lines up."""

    metadata = {"name": "BitsModule", "description": "Bits.", "parameters": BitsParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/bits.frag"
    texture_format = "rgba8"

    def __init__(self, params: BitsParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "bits"

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> BitsUniforms:
        size = self._resolve_resolution()
        return {
            "u_resolution": size,
            "u_frame": frame_units(*size),
            "u_input_texture": self.params.input_texture,
            "u_depth": min(max(int(self.value("depth")), 1), 16),
            "u_strips": min(max(int(self.value("strips")), 1), 64),
            "u_column": max(int(self.value("column")), 1),
            "u_taper": min(max(self.value("taper"), 0.1), 1.0),
            "u_gap": max(round(self.value("gap")), 0),
            "u_gain": self.value("gain"),
            "u_signed": int(self.value("signed")),
        }
