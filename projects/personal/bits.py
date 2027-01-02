"""Bits: the sound itself, written out in binary. Nothing else is drawn.

A held tone stands still as a symmetrical grating. A click is a rupture that is gone two frames later, a kick
opens wide bars by the middle line. In a gap between two sounds the last bars stand; silence is black.

Run it with ``oblique live projects.personal.bits --width 1920 --height 1080``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import moderngl
import numpy as np

from oblique import ObliquePatch
from oblique.core.params import param
from oblique.core.renderer import target_pool
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.base_processing_operator import HopOperator
from projects.precise.track import audio_input

COLUMNS = 4096  # samples kept, more than the units across any frame
SEARCH = 1024  # samples in which a rising edge is looked for
QUIET = 0.002  # peak under which nothing is heard
HOLD = 0.6  # seconds the last bars stand after that. Going black between two hits would be a flash each time


class Waveform(HopOperator[np.ndarray]):
    """The newest samples, shaped ``(COLUMNS, 2)``, starting where the wave rises through zero.

    Like the trigger of an oscilloscope, that start makes a steady tone stand still.
    """

    window = COLUMNS + SEARCH

    def __init__(self, audio: BaseAudioInput, columns: int) -> None:
        super().__init__()
        self.audio_input = audio
        self.columns = min(columns, COLUMNS)
        self.reset()

    def reset(self) -> None:
        self._heard = np.zeros((self.window, 2), dtype=np.float32)
        self._last_sound = -HOLD

    def step(self, window: np.ndarray, hop_time: float) -> None:
        if np.abs(window[-self.hop :]).max() > QUIET:
            self._last_sound = hop_time
        elif hop_time - self._last_sound < HOLD:
            return
        self._heard = window[:, [0, -1]]  # both sides of a stereo sound, or a mono one twice

    def value(self) -> np.ndarray:
        heard = self._heard[-(self.columns + SEARCH) :]
        mono = heard.sum(axis=1)
        rises = np.flatnonzero((mono[: SEARCH - 1] <= 0.0) & (mono[1:SEARCH] > 0.0))
        start = int(rises[-1]) + 1 if len(rises) else SEARCH
        return heard[start : start + self.columns]


@dataclass
class BitsParams(BaseAVParams):
    """What a performer can lean on."""

    audio: BaseAudioInput = field(kw_only=True)
    depth: ParamInt = param(12, min=3, max=16, doc="Bits shown on each side of the middle line, with the sign.")
    taper: ParamFloat = param(0.88, min=0.5, max=1.0, doc="Height of a row over that of its inner neighbour.")
    gap: ParamFloat = param(2.0, min=0.0, max=40.0, doc="Black between rows, in units.")
    gain: ParamFloat = param(1.0, min=0.0, max=16.0, doc="Level of the sound before it is written out.")
    even: ParamFloat = param(
        0.85, min=0.0, max=1.0, doc="How far quiet sounds are raised to loud ones. 0 is the bare samples, and flashes."
    )


class BitsUniforms(Uniforms, total=True):
    u_samples: moderngl.Texture
    u_depth: int
    u_taper: float
    u_gap: float


class BitsModule(BaseAVModule[BitsParams, BitsUniforms]):
    """Rows of bits about a middle line, left channel above and right channel below."""

    metadata = {"name": "BitsModule", "description": "The sound in binary.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "bits.frag")
    texture_format = "rgba8"

    def __init__(self, params: BitsParams) -> None:
        super().__init__(params)
        width, height = self._resolve_resolution()
        self.wave = Waveform(params.audio, width // max(1, int(height / 1080 + 0.5)) + 1)

    def prepare_uniforms(self, t: float) -> BitsUniforms:
        heard = self.wave.process()
        peak = max(float(np.abs(heard).max()), QUIET)
        heard = heard * self.value("gain") * peak ** -min(max(self.value("even"), 0.0), 1.0)
        row = np.zeros((COLUMNS, 4), dtype=np.float32)
        row[: len(heard), :2] = heard
        samples = target_pool().acquire_persistent(self.uid, "samples", COLUMNS, 1, "rgba32f", moderngl.NEAREST)
        samples.texture.write(row.tobytes())
        return {
            "u_resolution": self._resolve_resolution(),
            "u_samples": samples.texture,
            "u_depth": min(max(int(self.value("depth")), 1), 16),
            "u_taper": self.value("taper"),
            "u_gap": round(self.value("gap")),
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    bits = BitsModule(BitsParams(width=width, height=height, name="bits", audio=audio))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: bits)
