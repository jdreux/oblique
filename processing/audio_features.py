"""Drum-aware audio features for performance patches.

One :class:`AudioFeatures` instance turns any ``BaseAudioInput`` (file or live
device) into a small set of musical signals: kick, bass, mid, hat, overall
energy and a log-spaced spectrum.

Unlike the ``process()`` operators, features are advanced explicitly, once per
frame, with the patch clock. That makes them independent of the frame rate and
of the audio chunk size, safe to share between modules, and repeatable in
offline renders.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

from inputs.audio.core.base_audio_input import BaseAudioInput

_N_FFT = 4096
KICK_SHARE = 0.55


class AutoGain:
    """Normalise a signal by its recent peak so quiet and loud sources both reach 1.0."""

    def __init__(self, floor: float, half_life: float = 12.0) -> None:
        self.floor = floor
        self.half_life = half_life
        self.peak = floor

    def __call__(self, value: float, dt: float) -> float:
        self.peak = max(value, self.floor, self.peak * 0.5 ** (dt / self.half_life))
        return value / self.peak


class AudioFeatures:
    """Per-frame musical features, all in ``[0, 1]``.

    Attributes
    ----------
    kick, hat:
        Onset envelopes: instant attack, short exponential release.
    bass, mid, energy:
        Smoothed levels.
    groove:
        Slow measure of how present the kick is. Falls to 0 in a breakdown.
    spectrum:
        ``num_bands`` log-spaced levels from 40 Hz to 12 kHz.
    kick_count:
        Number of kicks heard so far.
    """

    def __init__(self, audio_input: BaseAudioInput, num_bands: int = 64) -> None:
        self.audio_input = audio_input
        self.num_bands = num_bands
        self.kick = self.hat = self.bass = self.mid = self.energy = self.groove = 0.0
        self.kick_count = 0
        self.spectrum = np.zeros(num_bands, dtype=np.float32)

        freqs = np.fft.rfftfreq(_N_FFT, 1.0 / audio_input.sample_rate)
        self._freqs = freqs
        centres = np.geomspace(40.0, 12_000.0, num_bands)
        self._centre_bins = np.interp(centres, freqs, np.arange(len(freqs)))
        self._tilt = (centres / 40.0) ** 0.45  # music falls off with frequency
        self._gains = {
            "kick": AutoGain(2e-3),
            "hat": AutoGain(2e-4),
            "bass": AutoGain(2e-3),
            "mid": AutoGain(1e-3),
            "energy": AutoGain(5e-3),
            "spectrum": AutoGain(2e-3),
        }
        self._prev_low = 0.0
        self._prev_high = 0.0
        self._last_t: float | None = None
        self._last_kick_t = -1.0
        self._streak = 0  # kicks in a row; a stray hit or two is not a groove

    def bind(self, name: str) -> Callable[[], float]:
        """Return a callable for use as a ``ParamFloat``."""
        if not hasattr(self, name):
            raise AttributeError(f"AudioFeatures has no feature '{name}'")
        return lambda: float(getattr(self, name))

    def _level(self, mag: np.ndarray, low: float, high: float) -> float:
        band = mag[(self._freqs >= low) & (self._freqs < high)]
        return float(np.sqrt(np.sum(band * band))) if band.size else 0.0

    def update(self, t: float) -> None:
        """Advance the features to patch time *t*. Repeated calls for one *t* are ignored."""
        if self._last_t is not None and t == self._last_t:
            return
        dt = 1.0 / 60.0 if self._last_t is None else min(max(t - self._last_t, 1e-3), 0.1)
        self._last_t = t

        data = self.audio_input.peek(n_buffers=4)
        if data is None or data.size == 0:
            mono = np.zeros(1024, dtype=np.float32)
        else:
            mono = data.mean(axis=1) if data.ndim == 2 else data
        long = mono[-_N_FFT:]
        # The short window is what makes onsets land on the right frame.
        short = mono[-1024:]
        long_mag = np.abs(np.fft.rfft(long * np.hanning(len(long)), _N_FFT)) * 2.0 / len(long)
        short_mag = np.abs(np.fft.rfft(short * np.hanning(len(short)), _N_FFT)) * 2.0 / len(short)

        low = self._level(short_mag, 35.0, 110.0)
        high = self._level(short_mag, 6_000.0, 16_000.0)
        # A kick has to stand out from the whole mix, so pads and stabs do not trigger it.
        self._gains["kick"].floor = max(2e-3, 0.25 * self._gains["energy"].peak)
        kick_onset = self._gains["kick"](max(0.0, low - self._prev_low), dt)
        hat_onset = self._gains["hat"](max(0.0, high - self._prev_high), dt)
        # Stabs and pads also have some low end. In a kick, the low end is most of the sound.
        kick_like = low > KICK_SHARE * self._level(short_mag, 35.0, 16_000.0)
        # The references lag behind in both directions. Going up, that sums a rise that is
        # spread over several frames; going down, it keeps a decay from looking like a new hit.
        self._prev_low += (low - self._prev_low) * (
            1.0 - math.exp(-dt / (0.05 if low > self._prev_low else 0.11))
        )
        self._prev_high += (high - self._prev_high) * (
            1.0 - math.exp(-dt / (0.02 if high > self._prev_high else 0.04))
        )

        if kick_like and kick_onset > 0.35 and t - self._last_kick_t > 0.18:
            self.kick = max(self.kick, min(1.0, 0.55 + 0.45 * kick_onset))
            self.kick_count += 1
            self._streak = self._streak + 1 if t - self._last_kick_t < 1.1 else 1
            self._last_kick_t = t
        else:
            self.kick *= math.exp(-dt / 0.16)
        self.hat = max(self.hat * math.exp(-dt / 0.07), min(1.0, hat_onset) ** 1.5)

        self.bass = self._follow(self.bass, "bass", self._level(long_mag, 35.0, 160.0), dt, 0.03, 0.22)
        self.mid = self._follow(self.mid, "mid", self._level(long_mag, 250.0, 2_500.0), dt, 0.04, 0.35)
        rms = float(np.sqrt(np.mean(np.square(long))))
        self.energy = self._follow(self.energy, "energy", rms, dt, 0.4, 1.2)

        present = 1.0 if self._streak >= 3 and 0.0 <= t - self._last_kick_t < 1.1 else 0.0
        self.groove += (present - self.groove) * (1.0 - math.exp(-dt / (0.12 if present else 0.4)))

        bands = np.interp(self._centre_bins, np.arange(len(long_mag)), long_mag) * self._tilt
        peak = float(bands.max())
        gain = self._gains["spectrum"]
        gain(peak, dt)
        target = np.sqrt(np.clip(bands / gain.peak, 0.0, 1.0))
        rate = np.where(target > self.spectrum, 1.0 - math.exp(-dt / 0.02), 1.0 - math.exp(-dt / 0.18))
        self.spectrum += ((target - self.spectrum) * rate).astype(np.float32)

    def _follow(
        self, current: float, gain: str, level: float, dt: float, attack: float, release: float
    ) -> float:
        target = min(1.0, self._gains[gain](level, dt))
        tau = attack if target > current else release
        return current + (target - current) * (1.0 - math.exp(-dt / tau))
