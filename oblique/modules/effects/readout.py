"""Find the place in a picture that stands out at a hit, cross it with hairlines and read it out large."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamBool,
    ParamFloat,
    ParamInt,
    ParamStr,
    ParamTexture,
    TexturePass,
    Uniforms,
)
from oblique.modules.core.units import cells, frame_units, whole

FIND = ("change", "bright")


@dataclass
class ReadoutParams(BaseAVParams):
    """Parameters of the readout."""

    input_texture: ParamTexture = field(metadata={"description": "The picture that is drawn over."})
    values_texture: ParamTexture | None = field(
        default=None, metadata={"description": "The picture that is searched and read. The same one when not given."}
    )
    hits: ParamInt = param(
        0, min=0, max=100000, doc="Looks again each time this changes. Bind it to `kick_count`. Nothing shows at 0."
    )
    find: ParamStr | Literal["change", "bright"] = field(
        default="change",
        metadata={"description": "change: the brightest cell of those that just got brighter. bright: of all."},
    )
    rise: ParamFloat = param(
        0.07, min=0.0, max=1.0, unit="s", doc="How long after a hit it goes on looking for a brighter cell."
    )
    cell: tuple[ParamFloat, ParamFloat] = param(
        (20.0, 14.0), min=4.0, max=400.0, doc="Width and height of a cell, in pixels of a frame 1080 high."
    )
    size: ParamInt = param(40, min=0, max=200, doc="Dot of the large figures, in the same pixels. 0 leaves them out.")
    place: tuple[ParamFloat, ParamFloat] = param(
        (0.4, 0.2),
        min=-2.0,
        max=2.0,
        doc="Where the large figures stand, right and up from the middle, in frame heights.",
    )
    invert: ParamBool = param(False, min=0, max=1, doc="Large figures in black on white. Keep them small then.")
    line: ParamInt = param(2, min=0, max=40, doc="Width of the hairlines, in pixels of a frame 1080 high. 0 is none.")
    color: str = field(default="#ffffff", metadata={"description": "Colour of the hairlines, as #rrggbb."})
    show: ParamBool = param(True, min=0, max=1, doc="Off leaves the picture alone, such as while the drums rest.")


class ReadoutUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_input_texture: BaseAVModule
    u_values_texture: BaseAVModule
    u_found: TexturePass
    u_cell: tuple[int, int]
    u_size: int
    u_place: tuple[int, int]
    u_invert: int
    u_line: int
    u_color: tuple[float, float, float]
    u_show: int


@oblique_module(
    category="effects",
    description="At each hit finds the cell of a picture that just lit up, crosses it with hairlines over the whole "
    "frame, and shows its number large.",
    tags=["data", "precise", "rhythmic", "accent", "text"],
    cost_hint="low",
    output="display",
    example="history.to(FiguresModule).to(ReadoutModule, values_texture=history, hits=lambda: features.kick_count)",
)
class ReadoutModule(BaseAVModule[ReadoutParams, ReadoutUniforms]):
    """The search runs on the graphics card, so any picture can be read."""

    metadata = {"name": "ReadoutModule", "description": "Readout.", "parameters": ReadoutParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/readout.frag"
    texture_format = "rgba8"
    optional_uniforms = frozenset({"u_values_texture"})  # read by the passes that search, not by the main one

    def __init__(self, params: ReadoutParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "readout"
        self._hits = 0
        self._hit_t = 0.0
        self._last_t = 0.0

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> ReadoutUniforms:
        size = self._resolve_resolution()
        frame, cell = frame_units(*size), whole(self.value("cell"), 2)
        columns, rows = cells(frame, cell)
        find = self._resolve_param(self.params.find)
        if find not in FIND:
            raise ValueError(f"ReadoutModule: find is '{find}', and must be one of {', '.join(FIND)}.")

        hits = int(self.value("hits"))
        if hits != self._hits or t < self._last_t:
            self._hits, self._hit_t = hits, t
        self._last_t = t
        looking = hits > 0 and t - self._hit_t <= self.value("rise")

        shaders = "modules/effects/shaders/"
        levels = TexturePass(
            shaders + "readout_cells.frag", name="cells", width=columns, height=rows, ping_pong=True, format="rgba32f"
        )
        found = TexturePass(
            shaders + "readout_find.frag",
            uniforms={
                "u_cells": levels,
                "u_new": int(looking and t == self._hit_t),
                "u_looking": int(looking),
                "u_change": int(find == "change"),
            },
            name="find",
            width=1,
            height=1,
            ping_pong=True,
            format="rgba32f",
        )
        values, place = self.params.values_texture, self.value("place")
        red, green, blue = (int(self.params.color.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
        return {
            "u_resolution": size,
            "u_frame": frame,
            "u_input_texture": self.params.input_texture,
            "u_values_texture": self.params.input_texture if values is None else values,
            "u_found": found,
            "u_cell": cell,
            "u_size": max(int(self.value("size")), 0),
            "u_place": (frame[0] // 2 + round(place[0] * frame[1]), frame[1] // 2 + round(place[1] * frame[1])),
            "u_invert": int(self.value("invert")),
            "u_line": max(int(self.value("line")), 0),
            "u_color": (red, green, blue),
            "u_show": int(bool(self.value("show")) and hits > 0),
        }
