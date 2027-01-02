"""Shift: a single ruling of lines, cut by squares that turn it. The squares have no outline and no fill.

When every square agrees with the one around it there is nothing but parallel lines. A kick turns each a step
further than the last, and a deep form opens. The spectrum sets how heavy the lines are in each square.

Run it with ``oblique live projects.precise.shift --width 1920 --height 1080``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from oblique import AudioFeatures, Ease, ObliquePatch, Score
from oblique.core.params import param
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from projects.precise.track import audio_input

MOST = 11  # squares; the shader has one weight more, for the ground
TURNS = (15.0, 45.0, 30.0, 90.0, -15.0, 60.0, -30.0, -45.0)  # degrees, one for each kick


@dataclass
class ShiftParams(BaseAVParams):
    """What a performer can lean on."""

    score: Score = field(kw_only=True)
    pitch: ParamFloat = param(9.0, min=3.0, max=80.0, doc="Units from line to line.")
    count: ParamInt = param(9, min=0, max=MOST, doc="Squares, one inside the other.")
    size: ParamFloat = param(0.46, min=0.05, max=2.0, doc="Half the side of the largest, in frame heights.")
    shrink: ParamFloat = param(0.8, min=0.3, max=0.98, doc="Size of each square over that of the one around it.")
    lean: ParamFloat = param(1.0, min=-2.0, max=2.0, doc="How far the sides turn with the lines.")


class ShiftUniforms(Uniforms, total=True):
    u_pitch: float
    u_count: int
    u_size: float
    u_shrink: float
    u_turn: float
    u_lean: float
    u_center: tuple[float, float]
    u_weight: list[float]


class ShiftModule(BaseAVModule[ShiftParams, ShiftUniforms]):
    """The ruling and its squares, turned by the hits of a :class:`Score`."""

    metadata = {"name": "ShiftModule", "description": "A ruling cut by squares.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "shift.frag")
    texture_format = "rgba8"

    def __init__(self, params: ShiftParams) -> None:
        super().__init__(params)
        self.turn = Ease(0.0, 0.05)
        self.near = Ease(1.0, 0.05)
        self.weights = [Ease(0.12, 0.06) for _ in range(MOST + 1)]

    def prepare_uniforms(self, t: float) -> ShiftUniforms:
        s = self.params.score
        f, count = s.f, min(max(int(self.value("count")), 0), MOST)
        if s.drums:
            turn = self.turn.to(TURNS[f.kick_count % len(TURNS)], s.dt, 0.05)
        else:  # drawn open a little, and closed again
            turn = self.turn.to(4.0 * math.sin(0.5 * s.since) if s.drop else 0.0, s.dt, 0.4)
        spectrum, share = f.spectrum, len(f.spectrum) // (MOST + 1)
        levels = [max(spectrum[k * share : (k + 1) * share]) for k in range(MOST + 1)]
        loudest = max(*levels, 0.2)
        weights = [e.to(0.12 + 0.72 * (v / loudest) ** 2, s.dt) for e, v in zip(self.weights, levels)]
        pitch = max(round(self.value("pitch")), 1)
        weights[0] = 1.0 / pitch  # the ground keeps still, one unit thin
        wide = s.drums and s.drop > 1  # the last drop is seen from inside
        angle = math.radians(turn)
        return {
            "u_resolution": self._resolve_resolution(),
            "u_pitch": pitch,
            "u_count": count,
            "u_size": self.value("size") * self.near.to(2.2 if wide else 1.0, s.dt),
            "u_shrink": self.value("shrink"),
            "u_turn": angle,
            "u_lean": angle * self.value("lean"),
            "u_center": (0.0, 0.0),
            "u_weight": weights,
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio))
    shift = ShiftModule(ShiftParams(width=width, height=height, name="shift", score=score))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: shift)
