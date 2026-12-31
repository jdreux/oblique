"""The hits and the loudness of one sound, such as a single track of a machine."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np

from oblique.core.listening import read_as
from oblique.processing.audio_features import ENVELOPE_TAU, ONSET_THRESHOLD, AutoGain, _Onset
from oblique.processing.base_processing_operator import HopOperator
from oblique.processing.score import NEVER

if TYPE_CHECKING:
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

GAP = 0.08  # hits are at least this many seconds apart
KEPT = 8
_REFERENCE = (0.06, 1024 / 44_100)  # how long ago the loudness was heard that a hit has to rise above
_ATTACK, _RELEASE = 0.01, 0.15  # seconds, of the level
_VALUES = ("level", "hit", "age", "count")


class Hits(HopOperator["Hits"]):
    """
    Finds every hit of a sound that is alone on its input, whatever sound it is.

    ``AudioFeatures`` looks for a kick and a hat in a mix. This takes any sharp rise of the loudness, so
    it is for one track: ``Hits(box["track 3"])``, or shorter ``box["track 3"].hit``.

    Attributes
    ----------
    level:
        Loudness from 0 to 1 after automatic gain.
    hit:
        1.0 at a hit, then decaying with a 0.12 s time constant.
    hits:
        Seconds since each of the last eight hits, newest first; 99 for one that has not been.
    age:
        The first of them.
    count:
        Hits so far.
    """

    window = 512

    def __init__(self, audio_input: BaseAudioInput, name: str = "") -> None:
        super().__init__()
        self.audio_input = audio_input
        self.name = name
        self.reset()

    def reset(self) -> None:
        self._now = self._level = 0.0
        self._count = 0
        self._times: deque[float] = deque(maxlen=KEPT)
        self._gain = AutoGain(5e-3)
        self._onset = _Onset(2e-3, _REFERENCE)

    def value(self) -> Hits:
        return self

    def step(self, window: np.ndarray, hop_time: float) -> None:
        dt = self.hop / self._rate
        # Each side by itself, so that a wide sound does not cancel out
        rms = math.sqrt(float(np.vdot(window, window)) / window.size)
        self._now = hop_time
        target = min(1.0, self._gain(rms, dt))
        self._level += (target - self._level) * (1.0 - math.exp(-dt / (_ATTACK if target > self._level else _RELEASE)))
        rise = self._onset(rms, dt, hop_time < 1.5 * dt)
        if rise > ONSET_THRESHOLD and (not self._times or hop_time - self._times[-1] > GAP):
            self._times.append(hop_time)
            self._count += 1

    def _read(self, name: str, read: Callable[[Hits], Any]) -> Any:
        return read_as(f"{self.name} {name}".strip(), lambda: read(self.process()))

    @property
    def level(self) -> float:
        return self._read("level", lambda state: state._level)

    @property
    def hit(self) -> float:
        return self._read(
            "hit", lambda state: math.exp(-(state._now - state._times[-1]) / ENVELOPE_TAU) if state._times else 0.0
        )

    @property
    def hits(self) -> list[float]:
        return self._read("hits", lambda state: state._ages())

    @property
    def age(self) -> float:
        return self._read("age", lambda state: state._ages()[0])

    @property
    def count(self) -> int:
        return self._read("count", lambda state: state._count)

    def _ages(self) -> list[float]:
        ages = [min(self._now - time, NEVER) for time in reversed(self._times)]
        return ages + [NEVER] * (KEPT - len(ages))

    def bind(self, name: str) -> Callable[[], float]:
        """One of the numbers above as a function, for use as a module's value."""
        if name not in _VALUES:
            raise AttributeError(f"Hits has no number '{name}'. Valid names: {', '.join(_VALUES)}.")
        return lambda: float(getattr(self, name))
