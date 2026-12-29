"""Drum-aware audio features for performance patches.

One :class:`AudioFeatures` instance turns any ``BaseAudioInput`` (file or live
device) into the musical signals a patch needs: kick and hat hits, levels, a
spectrum, tempo and section.

It is a :class:`~oblique.processing.base_processing_operator.HopOperator`, so it
advances on the audio clock. Hits, their times and every value are the same at
any frame rate, and reading an attribute brings the object up to date for the
current frame: a patch has nothing to call each frame.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Callable

import numpy as np

from oblique.core.logger import warning
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.processing.base_processing_operator import HopOperator

KICK_SHARE = 0.55  # in a kick, the low band is at least this much of the whole short window
ONSET_THRESHOLD = 0.35  # rise needed for a hit, as a share of the largest recent rise
KICK_GAP = 0.18  # kicks are at least this many seconds apart
HAT_GAP = 0.06
ENVELOPE_TAU = 0.12  # decay of the kick and hat envelopes, in seconds
GROOVE_GAP = 1.1  # kicks closer than this belong to one run; three of them make a groove
HITS_KEPT = 64  # kick and hat times remembered

_N_FFT = 4096  # also the long window, in samples
_SHORT = 1024  # the window onsets are found in, in samples
_SLOW = 2  # hops between updates of bass, mid, high and spectrum: still faster than any frame rate

# How long ago the loudness a hit has to rise above was heard, in seconds: (from, to). The
# near end is one short window, so the two windows compared share no samples.
_KICK_REFERENCE = (0.14, _SHORT / 44_100)
_HAT_REFERENCE = (0.06, _SHORT / 44_100)

_SCALARS = (
    "kick",
    "hat",
    "kick_count",
    "hat_count",
    "kick_age",
    "bass",
    "mid",
    "high",
    "energy",
    "groove",
    "tempo_bpm",
    "beat_phase",
    "section",
)


class AutoGain:
    """Normalise a signal by its recent peak so quiet and loud sources both reach 1.0."""

    def __init__(self, floor: float, half_life: float = 12.0) -> None:
        self.floor = floor
        self.half_life = half_life
        self.peak = floor

    def __call__(self, value: float, dt: float) -> float:
        self.peak = max(value, self.floor, self.peak * 0.5 ** (dt / self.half_life))
        return value / self.peak


class _Onset:
    """How far a band's level is above everything it did a moment ago, after automatic gain."""

    def __init__(self, floor: float, reference: tuple[float, float]) -> None:
        self.gain = AutoGain(floor)
        self.reference = reference
        self._levels: deque[float] = deque()
        self._skip = 1  # newest hops left out of the reference

    def __call__(self, level: float, dt: float, at_start: bool) -> float:
        if not self._levels:
            oldest, newest = (max(1, round(seconds / dt)) for seconds in self.reference)
            self._skip = newest
            # Before time zero there is silence. Mid-track, assume the level was already there.
            self._levels = deque([0.0 if at_start else level] * oldest, maxlen=oldest)
        earlier = list(self._levels)
        rise = max(0.0, level - max(earlier[: len(earlier) - self._skip + 1]))
        self._levels.append(level)
        return self.gain(rise, dt)


class AudioFeatures(HopOperator["AudioFeatures"]):
    """Musical features of an audio input, updated every 256 samples.

    Read them as attributes. All readers in a frame see the same state.
    :meth:`process` returns this object itself, brought up to date.

    Attributes
    ----------
    kick, hat:
        1.0 at a hit, then decaying with a 0.12 s time constant.
    kick_count, hat_count:
        Hits so far.
    kick_times, hat_times:
        Audio time in seconds of the last 64 hits: the end of the hop that found each one.
    kick_age:
        Seconds since the last kick, 0 before the first.
    bass, mid, high, energy:
        Smoothed levels from 0 to 1 after automatic gain.
    spectrum:
        ``num_bands`` log-spaced levels from 40 Hz to 12 kHz, as a list from 0 to 1.
    groove:
        Near 1 while kicks are steady (three or more, each within 1.1 s of the last), else
        near 0. It lets go as soon as the next kick is overdue by a tenth of the longest recent
        gap.
    tempo_bpm:
        From the median gap between the last 8 kicks, 0 until there are two gaps.
    beat_phase:
        0 to 1 through the current beat, counted from the last kick. 0 while the tempo is unknown.
    section:
        Goes up by one each time ``groove`` crosses 0.5.

    After the first read, a jump backwards or a gap of over 2 seconds, the features are rebuilt
    from the 2 seconds before the current time. Counts, times, tempo and ``section`` then start
    again from what was heard in those 2 seconds.
    """

    window = _N_FFT

    def __init__(self, audio_input: BaseAudioInput, num_bands: int = 64) -> None:
        super().__init__()
        self.audio_input = audio_input
        self.num_bands = num_bands
        self._warned = False

        freqs = np.fft.rfftfreq(_N_FFT, 1.0 / audio_input.sample_rate)

        def band(low: float, high: float) -> slice:
            return slice(*np.searchsorted(freqs, [low, high]))

        self._low = band(35.0, 110.0)
        self._hiss = band(6_000.0, 16_000.0)
        self._full = band(35.0, 16_000.0)
        self._bass_band = band(35.0, 160.0)
        self._mid_band = band(250.0, 2_500.0)
        self._high_band = band(2_500.0, 16_000.0)

        centres = np.geomspace(40.0, 12_000.0, num_bands)
        bins = np.interp(centres, freqs, np.arange(len(freqs)))
        self._bin = np.minimum(bins.astype(np.intp), len(freqs) - 2)
        self._fraction = bins - self._bin
        self._tilt = (centres / 40.0) ** 0.45  # music falls off with frequency

        self._short_window = np.hanning(_SHORT) * (2.0 / _SHORT)
        self._long_window = np.hanning(_N_FFT) * (2.0 / _N_FFT)
        self.reset()

    # -- analysis ---------------------------------------------------------

    def reset(self) -> None:
        self._now = 0.0
        self._kick = self._hat = self._bass = self._mid = self._high = self._energy = self._groove = 0.0
        self._kick_count = self._hat_count = 0
        self._kick_times: deque[float] = deque(maxlen=HITS_KEPT)
        self._hat_times: deque[float] = deque(maxlen=HITS_KEPT)
        self._gaps: deque[float] = deque(maxlen=4)  # between the kicks of the current run
        self._run = 0  # kicks in a row; a stray hit or two is not a groove
        self._tempo = 0.0
        self._section = 0
        self._in_groove = False
        self._spectrum = np.zeros(self.num_bands)
        self._kick_onset = _Onset(2e-3, _KICK_REFERENCE)
        self._hat_onset = _Onset(2e-4, _HAT_REFERENCE)
        self._gains = {
            "bass": AutoGain(2e-3),
            "mid": AutoGain(1e-3),
            "high": AutoGain(5e-4),
            "energy": AutoGain(5e-3),
            "spectrum": AutoGain(2e-3),
        }

    def value(self) -> AudioFeatures:
        return self

    def step(self, window: np.ndarray, hop_time: float) -> None:
        dt = self.hop / self._rate
        at_start = hop_time < 1.5 * dt
        mono = _mono(window)
        # The short window is what puts onsets on time.
        short = np.abs(np.fft.rfft(mono[-_SHORT:] * self._short_window, _N_FFT))
        self._now = hop_time

        rms = math.sqrt(float(np.dot(mono, mono)) / len(mono))
        self._energy = self._follow(self._energy, "energy", rms, dt, 0.4, 1.2)
        self._find_kick(short, dt, at_start)
        self._find_hat(short, dt, at_start)
        self._track_groove(dt)
        # The long transform is half the cost of a hop, and none of the detection needs it.
        if round(hop_time / dt) % _SLOW == 0:
            self._track_levels(mono, _SLOW * dt)

    def _track_levels(self, mono: np.ndarray, dt: float) -> None:
        long = np.abs(np.fft.rfft(mono * self._long_window))
        self._bass = self._follow(self._bass, "bass", _level(long[self._bass_band]), dt, 0.03, 0.22)
        self._mid = self._follow(self._mid, "mid", _level(long[self._mid_band]), dt, 0.04, 0.35)
        self._high = self._follow(self._high, "high", _level(long[self._high_band]), dt, 0.02, 0.18)
        self._track_spectrum(long, dt)

    def _find_kick(self, short: np.ndarray, dt: float, at_start: bool) -> None:
        low = _level(short[self._low])
        # A kick has to stand out from the whole mix, so pads and stabs do not trigger it.
        self._kick_onset.gain.floor = max(2e-3, 0.25 * self._gains["energy"].peak)
        onset = self._kick_onset(low, dt, at_start)
        last = self._kick_times[-1] if self._kick_times else -math.inf
        # Stabs and pads also have some low end. In a kick, the low end is most of the sound.
        if onset > ONSET_THRESHOLD and self._now - last >= KICK_GAP and low > KICK_SHARE * _level(short[self._full]):
            if self._now - last < GROOVE_GAP:
                self._run += 1
                self._gaps.append(self._now - last)
            else:
                self._run = 1
                self._gaps.clear()
            self._kick_times.append(self._now)
            self._kick_count += 1
            self._tempo = self._estimate_tempo()
        self._kick = self._envelope(self._kick_times)

    def _find_hat(self, short: np.ndarray, dt: float, at_start: bool) -> None:
        onset = self._hat_onset(_level(short[self._hiss]), dt, at_start)
        last = self._hat_times[-1] if self._hat_times else -math.inf
        if onset > ONSET_THRESHOLD and self._now - last >= HAT_GAP:
            self._hat_times.append(self._now)
            self._hat_count += 1
        self._hat = self._envelope(self._hat_times)

    def _envelope(self, times: deque[float]) -> float:
        return math.exp(-(self._now - times[-1]) / ENVELOPE_TAU) if times else 0.0

    def _estimate_tempo(self) -> float:
        times = list(self._kick_times)[-8:]
        gaps = [b - a for a, b in zip(times, times[1:]) if b - a <= 2.0]  # longer is a pause
        return 60.0 / float(np.median(gaps)) if len(gaps) >= 2 else 0.0

    def _track_groove(self, dt: float) -> None:
        present = False
        if self._run >= 3:
            overdue = min(GROOVE_GAP, 1.1 * max(self._gaps))
            present = self._now - self._kick_times[-1] < overdue
        tau = 0.12 if present else 0.025
        self._groove += (float(present) - self._groove) * (1.0 - math.exp(-dt / tau))
        if (self._groove > 0.5) != self._in_groove:
            self._in_groove = not self._in_groove
            self._section += 1

    def _track_spectrum(self, long: np.ndarray, dt: float) -> None:
        bands = (long[self._bin] * (1.0 - self._fraction) + long[self._bin + 1] * self._fraction) * self._tilt
        gain = self._gains["spectrum"]
        gain(float(bands.max(initial=0.0)), dt)
        target = np.sqrt(np.clip(bands / gain.peak, 0.0, 1.0))
        rate = np.where(target > self._spectrum, 1.0 - math.exp(-dt / 0.02), 1.0 - math.exp(-dt / 0.18))
        self._spectrum += (target - self._spectrum) * rate

    def _follow(self, current: float, gain: str, level: float, dt: float, attack: float, release: float) -> float:
        target = min(1.0, self._gains[gain](level, dt))
        tau = attack if target > current else release
        return current + (target - current) * (1.0 - math.exp(-dt / tau))

    # -- reading ----------------------------------------------------------

    def bind(self, name: str) -> Callable[[], float]:
        """Return a callable for use as a ``ParamFloat``."""
        if name not in _SCALARS:
            raise AttributeError(f"AudioFeatures has no feature '{name}'. Valid names: {', '.join(_SCALARS)}.")
        return lambda: float(getattr(self, name))

    def update(self, t: float) -> None:
        """Does nothing: reading a feature updates it. Kept so that older patches run."""
        if not self._warned:
            self._warned = True
            warning("AudioFeatures.update(t) is no longer needed and does nothing. Remove the call.")

    @property
    def kick(self) -> float:
        return self.process()._kick

    @property
    def hat(self) -> float:
        return self.process()._hat

    @property
    def kick_count(self) -> int:
        return self.process()._kick_count

    @property
    def hat_count(self) -> int:
        return self.process()._hat_count

    @property
    def kick_times(self) -> list[float]:
        return list(self.process()._kick_times)

    @property
    def hat_times(self) -> list[float]:
        return list(self.process()._hat_times)

    @property
    def kick_age(self) -> float:
        state = self.process()
        return state._now - state._kick_times[-1] if state._kick_times else 0.0

    @property
    def bass(self) -> float:
        return self.process()._bass

    @property
    def mid(self) -> float:
        return self.process()._mid

    @property
    def high(self) -> float:
        return self.process()._high

    @property
    def energy(self) -> float:
        return self.process()._energy

    @property
    def spectrum(self) -> list[float]:
        return self.process()._spectrum.tolist()

    @property
    def groove(self) -> float:
        return self.process()._groove

    @property
    def tempo_bpm(self) -> float:
        return self.process()._tempo

    @property
    def beat_phase(self) -> float:
        state = self.process()
        if not state._tempo:
            return 0.0
        return ((state._now - state._kick_times[-1]) * state._tempo / 60.0) % 1.0

    @property
    def section(self) -> int:
        return self.process()._section


def _mono(window: np.ndarray) -> np.ndarray:
    # Stereo by hand: mean(axis=1) costs more than the two FFTs together.
    if window.shape[1] == 2:
        return (window[:, 0] + window[:, 1]) * np.float64(0.5)
    return window.mean(axis=1, dtype=np.float64)


def _level(mags: np.ndarray) -> float:
    return math.sqrt(float(np.dot(mags, mags)))
