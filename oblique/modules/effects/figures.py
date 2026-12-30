"""Print the brightness of a picture as a table of figures, from 00 to 99."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms
from oblique.modules.core.units import frame_units, whole


@dataclass
class FiguresParams(BaseAVParams):
    """Parameters of the figures."""

    input_texture: ParamTexture = field(metadata={"description": "The picture that is read, one number to a cell."})
    cell: tuple[ParamFloat, ParamFloat] = param(
        (20.0, 14.0),
        min=10.0,
        max=400.0,
        doc="Width and height of a cell, in pixels of a frame 1080 high. A figure fits from 10 by 7 on.",
    )
    gain: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Number that is printed for the same brightness.")
    floor: ParamFloat = param(0.08, min=0.0, max=1.0, doc="Below this a cell holds only a dot. Below black, nothing.")
    reverse: ParamFloat = param(0.75, min=0.0, max=1.01, doc="From here on a figure is printed black on white.")
    depth: ParamFloat = param(1.0, min=0.0, max=1.0, doc="How much greyer low numbers are. 0 prints all in white.")


class FiguresUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_input_texture: BaseAVModule
    u_cell: tuple[int, int]
    u_gain: float
    u_floor: float
    u_reverse: float
    u_depth: float


@oblique_module(
    category="effects",
    description="Prints a picture as a table of two-digit figures that can be read, one number to a cell. "
    "Bright cells are printed in reverse.",
    tags=["data", "precise", "grid", "monochrome", "text"],
    cost_hint="medium",
    output="display",
    example="history.to(FiguresModule)  # or any picture: source.to(FiguresModule, gain=1.5)",
)
class FiguresModule(BaseAVModule[FiguresParams, FiguresUniforms]):
    """The figures grow with the cell, in whole pixels."""

    metadata = {"name": "FiguresModule", "description": "Figures.", "parameters": FiguresParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/figures.frag"
    texture_format = "rgba8"

    def __init__(self, params: FiguresParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "figures"

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> FiguresUniforms:
        size = self._resolve_resolution()
        return {
            "u_resolution": size,
            "u_frame": frame_units(*size),
            "u_input_texture": self.params.input_texture,
            "u_cell": whole(self.value("cell"), 7),
            "u_gain": self.value("gain"),
            "u_floor": self.value("floor"),
            "u_reverse": self.value("reverse"),
            "u_depth": min(max(self.value("depth"), 0.0), 1.0),
        }
