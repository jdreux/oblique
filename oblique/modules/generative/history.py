"""Write a list of numbers down again and again, a row at a time: a spectrogram, a log, a score."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl
import numpy as np

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamFloatList, Uniforms
from oblique.modules.core.units import cells, frame_units, whole


@dataclass
class HistoryParams(BaseAVParams):
    """Parameters of the history."""

    levels: ParamFloatList = field(
        metadata={
            "description": "The numbers of a row, from 0 to 1, such as lambda: features.spectrum. As many as you like."
        }
    )
    cell: tuple[ParamFloat, ParamFloat] = param(
        (20.0, 14.0), min=2.0, max=400.0, doc="Width and height of a number, in pixels of a frame 1080 high."
    )
    rate: ParamFloat = param(15.0, min=0.0, max=120.0, unit="Hz", doc="Rows written in a second.")
    gain: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Level that is written for the same number.")


class HistoryUniforms(Uniforms, total=True):
    u_frame: tuple[int, int]
    u_levels: moderngl.Texture
    u_cell: tuple[int, int]


@oblique_module(
    category="generative",
    description="Writes a list of numbers as a row of grey cells, row under row, and begins again at the top. "
    "With a spectrum it is a spectrogram that does not scroll.",
    tags=["data", "precise", "grid", "monochrome", "audio-reactive"],
    cost_hint="low",
    output="linear",
    example="HistoryModule(HistoryParams(width=width, height=height, levels=lambda: features.spectrum))"
    ".to(FiguresModule)",
)
class HistoryModule(BaseAVModule[HistoryParams, HistoryUniforms]):
    """The row being written follows the numbers until the next one begins, and the row after it is empty."""

    metadata = {"name": "HistoryModule", "description": "History.", "parameters": HistoryParams.__annotations__}
    frag_shader_path = "modules/generative/shaders/history.frag"

    def __init__(self, params: HistoryParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "history"
        self._table = np.zeros((0, 0, 4), dtype=np.float32)
        self._written = 0  # rows so far

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, width, height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> HistoryUniforms:
        size = self._resolve_resolution()
        frame, cell = frame_units(*size), whole(self.value("cell"), 2)
        columns, rows = cells(frame, cell)
        due = int(self.phase("rate", t))
        if self._table.shape[:2] != (rows, columns):
            if self._table.size:
                target_pool().release_persistent(self.uid, "levels", *self._table.shape[1::-1])
            self._table = np.full((rows, columns, 4), -1.0, dtype=np.float32)  # below 0 is not written
            self._written = due

        numbers = np.asarray(self._resolve_param(self.params.levels), dtype=np.float32)
        row = np.zeros(columns, dtype=np.float32)
        if len(numbers):
            row = np.clip(numbers[np.arange(columns) * len(numbers) // columns] * self.value("gain"), 0.0, 1.0)
        first = self._written + 1 if 0 < due - self._written <= rows else due
        for k in range(first, due + 1):
            self._table[k % rows] = row[:, None]
        if rows > 1:
            self._table[(due + 1) % rows] = -1.0
        self._written = due

        levels = target_pool().acquire_persistent(self.uid, "levels", columns, rows, "rgba32f", moderngl.NEAREST)
        levels.texture.write(self._table.tobytes())
        return {"u_resolution": size, "u_frame": frame, "u_levels": levels.texture, "u_cell": cell}
