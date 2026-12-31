"""Ratio: one sum in every cell of the frame, (x² + s·y²)·n mod 15360, lit where the result is small.

``n`` stays close to a simple fraction of 15360, and that is all the composition there is: near 1/3 the sums fall
into rings, near 2/5 into stripes. Every click moves ``n`` by one, every kick takes another fraction.

Run it with ``oblique live projects.precise.ratio --width 1920 --height 1080``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from oblique import AudioFeatures, ObliquePatch, Score
from oblique.core.params import param
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from projects.precise.track import BEAT, audio_input

BASE = 15360  # 1024 * 15, so that thirds and fifths of it are whole
# Width and height of a cell, the part of it that is lit, and s, by section
CODE = ((2, 2160), (2, 2160), 1)
BARS = ((2, 90), (2, 88), 1)
DASHES = ((4, 20), (3, 18), 1)
RINGS = ((4, 4), (3, 3), 1)
FRACTIONS = ((1, 3), (2, 5), (1, 4), (3, 7), (1, 6), (3, 8), (2, 7), (1, 2))


@dataclass
class RatioParams(BaseAVParams):
    """What a performer can lean on."""

    score: Score = field(kw_only=True)
    share: ParamFloat = param(0.3, min=0.02, max=0.9, doc="Share of the sums that are lit.")
    offset: ParamInt = param(0, min=-7680, max=7680, doc="Added to n.")


class RatioUniforms(Uniforms, total=True):
    u_cell: tuple[int, int]
    u_lit: tuple[int, int]
    u_step: int
    u_base: int
    u_shear: int
    u_share: float
    u_center: tuple[float, float]


class RatioModule(BaseAVModule[RatioParams, RatioUniforms]):
    """The formula, stepped by the hits of a :class:`Score`."""

    metadata = {"name": "RatioModule", "description": "Remainders of whole-number sums.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "ratio.frag")
    texture_format = "rgba8"

    def prepare_uniforms(self, t: float) -> RatioUniforms:
        s = self.params.score
        f = s.f
        if s.drums:
            cell, lit, shear = DASHES if s.drop > 1 else BARS
            part, whole = FRACTIONS[f.kick_count % len(FRACTIONS)]
            step = BASE * part // whole + 7 * (f.hat_count % 16 - 4)
            center = ((-1) ** f.kick_count * 480.0, 0.0) if s.drop > 1 else (-480.0, 0.0)
        elif s.drop:  # the drums rest: one great ring, closing by one step at a time
            cell, lit, shear = RINGS
            step, center = BASE // 3 + 1 + int(s.since / BEAT), (0.0, 0.0)
        else:
            cell, lit, shear = CODE
            step, center = 7 * (1 + f.hat_count), (-480.0, 0.0)
        return {
            "u_resolution": self._resolve_resolution(),
            "u_cell": cell,
            "u_lit": lit,
            "u_step": (step + int(self.value("offset"))) % BASE,
            "u_base": BASE,
            "u_shear": shear,
            "u_share": self.value("share"),
            "u_center": center,
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio))
    ratio = RatioModule(RatioParams(width=width, height=height, name="ratio", score=score))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: ratio)
