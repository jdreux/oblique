"""Table: the spectrum of the sound as a table of figures, 96 bands wide, written a row at a time.

It is a spectrogram that can be read. A cell shows its level from 00 to 99, and a loud one is printed in reverse.
At each kick the loudest cell of the row is found, crossed by hairlines and read out large.

Run it with ``oblique live projects.personal.table --width 1920 --height 1080``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import moderngl
import numpy as np

from oblique import AudioFeatures, ObliquePatch, Score
from oblique.core.params import param
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, Uniforms
from projects.precise.track import STEP, audio_input

BANDS = 96
CELL = (20, 14)  # units, as in the shader
SIDE = 256  # of the texture, in cells
# Where the large figures stand: column, row, size of a dot, and 1 for black on white. Only small ones are
# white, as a large white field that comes and goes is a flash.
PLATES = ((57, 10, 40, 0), (36, 52, 20, 1), (48, 30, 80, 0), (72, 8, 20, 1), (30, 12, 60, 0), (66, 54, 10, 1))
RISE = 0.07  # seconds after a kick in which its figure still grows


@dataclass
class TableParams(BaseAVParams):
    """What a performer can lean on."""

    score: Score = field(kw_only=True)
    rate: ParamFloat = param(2.0 / STEP, min=0.5, max=120.0, unit="Hz", doc="Rows written in a second.")
    gain: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Level that is written for the same sound.")


class TableUniforms(Uniforms, total=True):
    u_levels: moderngl.Texture
    u_table: tuple[int, int]
    u_head: int
    u_found: tuple[int, int, int]
    u_plate: tuple[int, int, int, int]


class TableModule(BaseAVModule[TableParams, TableUniforms]):
    """The table, written by the spectrum and read out by the kicks of a :class:`Score`."""

    metadata = {"name": "TableModule", "description": "The spectrum in figures.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "table.frag")
    texture_format = "rgba8"

    def __init__(self, params: TableParams) -> None:
        super().__init__(params)
        self.levels = np.full((SIDE, SIDE, 4), -1.0, dtype=np.float32)
        self.written: int | None = None  # rows so far
        self.kick = 0
        self.found = (0, 0, -1)

    def prepare_uniforms(self, t: float) -> TableUniforms:
        s = self.params.score
        f = s.f
        width, height = self._resolve_resolution()
        unit = max(1, int(height / 1080 + 0.5))
        columns = min(BANDS, width // unit // CELL[0])
        rows = min(SIDE, -(-height // unit // CELL[1]))

        due = int(self.phase("rate", t))
        spectrum = np.asarray(f.spectrum)
        bands = spectrum[np.arange(columns) * len(spectrum) // columns]
        row = np.clip(np.round(99.0 * bands * self.value("gain")), 0, 99)
        first = due if self.written is None or not 0 <= due - self.written <= rows else self.written + 1
        for k in range(first, due + 1):
            self.levels[k % rows, :columns, 0] = row
        self.written = due

        loudest = int(np.argmax(row))
        # The level takes a few frames to rise, and the figure counts up with it
        rising = f.kick_age < RISE and row[loudest] > self.found[2]
        if f.kick_count and (f.kick_count != self.kick or rising):
            self.kick = f.kick_count
            self.found = (loudest, due % rows, int(row[loudest]))
        elif not s.drums:
            self.found = (0, 0, -1)
        column, at, dot, white = PLATES[self.kick % len(PLATES)]
        dot = max(int(dot * min(columns / BANDS, rows / 78)), 2)  # smaller in a small frame, so that it fits
        levels = target_pool().acquire_persistent(self.uid, "levels", SIDE, SIDE, "rgba32f", moderngl.NEAREST).texture
        levels.write(self.levels.tobytes())
        return {
            "u_resolution": (width, height),
            "u_levels": levels,
            "u_table": (columns, rows),
            "u_head": (due + 1) % rows,
            "u_found": self.found,
            "u_plate": (column * columns // BANDS, at * rows // 78, dot, white),
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio, num_bands=BANDS))
    table = TableModule(TableParams(width=width, height=height, name="table", score=score))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: table)
