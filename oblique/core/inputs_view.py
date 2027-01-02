"""What comes into a running patch, as numbers small enough to send with every frame."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

BANDS = 32
_WINDOW = 2048  # samples
_LOW, _HIGH = 40.0, 16_000.0  # Hz, the ends of the bands
_FADE_S = 0.15  # in which a hit falls to a third


def sound(source: Any, at: float) -> dict[str, Any] | None:
    """The loudness and the bands of *source* at the time *at*, each 0 to 1, or ``None`` without sound."""
    timeline = getattr(source, "timeline", None)
    if timeline is None:
        return None
    window = timeline.read_window(at, _WINDOW).mean(axis=1)
    mags = np.abs(np.fft.rfft(window * np.hanning(_WINDOW))) * (4.0 / _WINDOW)
    edges = np.geomspace(_LOW, _HIGH, BANDS + 1) * _WINDOW / timeline.samplerate
    starts = np.minimum(edges[:-1].astype(int), len(mags) - 1)
    ends = np.maximum(np.minimum(edges[1:].astype(int), len(mags)), starts + 1)
    peaks = np.array([mags[start:end].max() for start, end in zip(starts, ends)])
    bands = np.clip(1.0 + np.log10(np.maximum(peaks, 1e-9)) / 3.0, 0.0, 1.0)  # from -60 dB
    return {"level": round(float(np.sqrt(np.mean(window**2))), 4), "bands": [round(float(b), 3) for b in bands]}


def as_number(name: str, value: Any, now: float) -> float | None:
    """A feature that was read, as one number to draw over time. Lists of hits become a flash at each hit."""
    if hasattr(value, "beat"):  # a clock: through the beat
        return value.beat % 1.0
    if isinstance(value, (list, tuple, np.ndarray)):
        if len(value) == 0:
            return 0.0
        if name.endswith("_times"):
            return _flash(now - float(value[-1]))
        if name.split()[-1] in ("kicks", "chords", "hits"):  # ages, the newest first
            return _flash(float(value[0]))
        value = np.max(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _flash(age: float) -> float:
    return math.exp(-max(0.0, age) / _FADE_S)
