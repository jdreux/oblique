"""The newest samples of a sound, for drawing it as it is."""

from __future__ import annotations

import numpy as np

from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.processing.base_processing_operator import HopOperator

SEARCH = 1024  # samples in which a rising edge is looked for
QUIET = 0.002  # peak under which nothing is heard


class Waveform(HopOperator[np.ndarray]):
    """The last *length* samples, shaped ``(length, 2)`` for left and right, from where the wave rises through zero.

    Like the trigger of an oscilloscope, that start makes a steady tone stand still. When the sound stops, its last
    samples are kept for *hold* seconds, so that a picture of it does not blink between two hits.
    """

    def __init__(self, audio: BaseAudioInput, length: int = 2048, hold: float = 0.0) -> None:
        super().__init__()
        self.audio_input = audio
        self.length = length
        self.hold = hold
        self.window = length + SEARCH
        self.reset()

    def reset(self) -> None:
        self._heard = np.zeros((self.window, 2), dtype=np.float32)
        self._last_sound = -np.inf

    def step(self, window: np.ndarray, hop_time: float) -> None:
        if np.abs(window[-self.hop :]).max() > QUIET:
            self._last_sound = hop_time
        elif hop_time - self._last_sound < self.hold:
            return
        self._heard = window[:, [0, -1]]  # both sides of a stereo sound, or a mono one twice

    def value(self) -> np.ndarray:
        mono = self._heard.sum(axis=1)
        rises = np.flatnonzero((mono[: SEARCH - 1] <= 0.0) & (mono[1:SEARCH] > 0.0))
        start = int(rises[-1]) + 1 if len(rises) else SEARCH
        return self._heard[start : start + self.length]
