"""One whole-number sum in every cell of the frame: barcodes, lattices and rings, or a raster for a picture."""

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
    ParamInt,
    ParamTexture,
    Uniforms,
)
from oblique.modules.core.units import frame_units, whole

BASE = 15360  # 1024 * 15, so that halves, thirds and fifths of it are whole


@dataclass
class RatioParams(BaseAVParams):
    """Parameters of the sums."""

    input_texture: ParamTexture | None = field(
        default=None,
        metadata={"description": "A picture to print with the pattern: brighter is denser. Without it all is even."},
    )
    fraction: tuple[ParamFloat, ParamFloat] = param(
        (1.0, 3.0), min=0.0, max=64.0, doc="Whole numbers. 1/3 gives rings, 2/5 stripes. Take another at each kick."
    )
    offset: ParamInt = param(1, min=-7680, max=7680, doc="Steps away from that fraction, which open the pattern out.")
    cell: tuple[ParamFloat, ParamFloat] = param(
        (4.0, 4.0), min=1.0, max=4096.0, doc="Width and height of a cell, in pixels of a frame 1080 high."
    )
    gap: tuple[ParamFloat, ParamFloat] = param(
        (1.0, 1.0), min=0.0, max=400.0, doc="Black at the right and upper side of a cell, in the same pixels."
    )
    shear: ParamInt = param(1, min=-16, max=16, doc="What the rows add. 1 closes rings, 0 draws upright bars only.")
    share: ParamFloat = param(0.3, min=0.0, max=4.0, doc="Share of the sums that are lit. For a picture, 1 or more.")
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-2.0, max=2.0, doc="Where the sums begin, right and up from the middle, in frame heights."
    )
    raw: ParamBool = param(
        False, min=0, max=1, doc="Show the remainders themselves, from black to white, for BitsModule or FiguresModule."
    )


class RatioUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_input_texture: moderngl.Texture
    u_cell: tuple[int, int]
    u_gap: tuple[int, int]
    u_origin: tuple[int, int]
    u_step: int
    u_base: int
    u_shear: int
    u_share: float
    u_raw: int


@oblique_module(
    category="generative",
    description="Whole-number sums, (x² + shear·y²)·n modulo 15360, lit where the remainder is small. "
    "Near a simple fraction they fall into bars, lattices and rings. It also prints a picture as such a raster.",
    tags=["data", "precise", "barcode", "monochrome", "geometric", "pattern"],
    cost_hint="low",
    output="display",
    example="RatioModule(RatioParams(width=width, height=height, cell=(2, 90), gap=(0, 2), "
    "offset=lambda: 7 * features.hat_count))  # or source.to(RatioModule, share=1.0)",
)
class RatioModule(BaseAVModule[RatioParams, RatioUniforms]):
    """Every pixel is black or white from 720 lines up, unless ``raw``."""

    metadata = {"name": "RatioModule", "description": "Ratio.", "parameters": RatioParams.__annotations__}
    frag_shader_path = "modules/generative/shaders/ratio.frag"

    def __init__(self, params: RatioParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "ratio"
        self._white: moderngl.Texture | None = None

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> RatioUniforms:
        size = self._resolve_resolution()
        frame = frame_units(*size)
        picture = self.params.input_texture
        if picture is None:
            if self._white is None:
                self._white = target_pool().upload(self.uid, 1, 1, b"\xff" * 4)
            picture = self._white
        part, parts = (round(v) for v in self.value("fraction"))
        center = self.value("center")
        return {
            "u_resolution": size,
            "u_frame": frame,
            "u_input_texture": picture,
            "u_cell": whole(self.value("cell")),
            "u_gap": whole(self.value("gap"), 0),
            "u_origin": (frame[0] // 2 + round(center[0] * frame[1]), frame[1] // 2 + round(center[1] * frame[1])),
            "u_step": (BASE * part // max(parts, 1) + int(self.value("offset"))) % BASE,
            "u_base": BASE,
            "u_shear": int(self.value("shear")) % BASE,
            "u_share": self.value("share"),
            "u_raw": int(self.value("raw")),
        }
