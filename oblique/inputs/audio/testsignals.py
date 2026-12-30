"""Deterministic test audio, synthesised on first use and cached.

====================  =========================================================
Name                  Signal (all 44.1 kHz stereo, 16-bit WAV)
====================  =========================================================
``groove``            An original 126 BPM track, about 47 s
``phrases``           Plucked notes, held chords and a few low drum hits, 48 s, no steady beat
``click120``          A full-scale click, 1 ms long, every 0.5 s, for 10 s
``silence``           10 s of zeros
``sweep``             A 20 Hz to 16 kHz exponential sine sweep over 10 s
====================  =========================================================

Files are cached in ``~/.cache/oblique/audio/``, or in ``$OBLIQUE_CACHE_DIR/audio/``
when that variable is set.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44_100
BPM = 126.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT
BARS = 24
_SECONDS = 10.0  # length of click120, silence and sweep


def _filter(x: np.ndarray, low: float = 0.0, high: float = 22_050.0) -> np.ndarray:
    """Zero-phase band-pass with soft edges."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    gain = 1.0 / (1.0 + (f / high) ** 6)
    if low > 0:
        gain *= 1.0 - 1.0 / (1.0 + (f / low) ** 6)
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


def _reverb(x: np.ndarray, seconds: float, seed: int) -> np.ndarray:
    """Stereo reverb: convolution with decaying noise."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    size = len(x) + n
    decay = np.exp(-6.0 * np.arange(n) / n)
    out = []
    for _ in range(2):
        ir = _filter(rng.standard_normal(n) * decay, 200, 6_000)
        ir /= np.sqrt(np.sum(ir**2))
        out.append(np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)])
    return np.stack(out, axis=1)


def _add(track: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * SR)
    end = min(start + len(sound), len(track))
    if start < end:
        track[start:end] += sound[: end - start] * gain


def _tone(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def _has_kick(bar: int) -> bool:
    """The groove's bars with a kick on every beat; the others are intro and breakdown."""
    return 4 <= bar < 12 or 16 <= bar < 24


def groove_kick_times() -> list[float]:
    """Where each kick of ``test:groove`` starts, in seconds: the ground truth for detectors."""
    return [
        int((bar * BAR + step * BEAT / 4) * SR) / SR for bar in range(BARS) if _has_kick(bar) for step in (0, 4, 8, 12)
    ]


def _groove() -> np.ndarray:  # noqa: C901
    """126 BPM, 24 bars: beatless intro, groove, breakdown and full drop. About 47 seconds."""
    rng = np.random.default_rng(7)
    total = BARS * BAR + 1.5
    n = int(total * SR)
    time = np.arange(n) / SR
    has_kick = [_has_kick(b) for b in range(BARS)]

    t = _tone(0.42)
    kick = np.sin(2 * np.pi * (46 * t + 115 * 0.035 * (1 - np.exp(-t / 0.035)))) * np.exp(-t / 0.15)
    kick += 0.25 * _filter(rng.standard_normal(len(t)), 1_500, 7_000) * np.exp(-t / 0.004)
    kick = np.tanh(kick * 1.8)

    t = _tone(0.09)
    closed = _filter(rng.standard_normal(len(t)), 7_500) * np.exp(-t / 0.018)
    t = _tone(0.3)
    opened = _filter(rng.standard_normal(len(t)), 6_000) * np.exp(-t / 0.09)
    t = _tone(0.25)
    clap = _filter(rng.standard_normal(len(t)), 900, 5_000) * np.exp(-t / 0.05)

    drums, hats, claps, bass, stab = (np.zeros(n) for _ in range(5))
    duck = np.ones(n)
    chords = [(174.6, 207.7, 261.6, 311.1), (155.6, 196.0, 233.1, 293.7)]
    for bar in range(BARS):
        t0 = bar * BAR
        full = bar >= 16
        for step in range(16):
            at = t0 + step * BEAT / 4
            if has_kick[bar] and step % 4 == 0:
                _add(drums, kick, at, 0.95)
                i = int(at * SR)
                m = min(int(0.3 * SR), n - i)
                duck[i : i + m] = np.minimum(duck[i : i + m], np.linspace(0.1, 1.0, m) ** 0.8)
            if has_kick[bar] and step % 4 != 0:
                s = _tone(BEAT / 4)
                note = 43.65 if step % 16 < 11 else 51.9
                wave = np.sin(2 * np.pi * note * s) + 0.35 * np.sin(4 * np.pi * note * s)
                _add(bass, np.tanh(1.5 * wave) * np.exp(-s / 0.12), at, 0.42)
            if bar >= 2 and not 12 <= bar < 14 and (step % 2 == 0 or full or rng.random() < 0.3):
                _add(hats, closed, at, 0.10 + 0.10 * rng.random())
            if (6 <= bar < 12 or full) and step % 4 == 2:
                _add(hats, opened, at, 0.17)
            if (8 <= bar < 12 or full) and step in (4, 12):
                _add(claps, clap, at, 0.4)
        chord = chords[(bar // 2) % 2]
        for step in (3, 10) if bar % 2 == 0 else (3, 6, 13):
            s = _tone(0.35)
            saw = sum(2 * ((f * d * s) % 1) - 1 for f in chord for d in (0.996, 1.004))
            cutoff = 700 + 2_600 * (bar % 12) / 12
            _add(stab, _filter(saw, 150, cutoff) * np.exp(-s / 0.09), t0 + step * BEAT / 4, 0.06)

    # Dub delay: dotted eighths
    echo, wet = int(0.75 * BEAT * SR), stab.copy()
    for k in range(1, 6):
        wet[echo * k :] += stab[: n - echo * k] * 0.55**k

    pad = np.zeros(n)
    for f in (87.3, 130.8, 174.6, 207.7, 261.6):
        for d in (0.997, 1.003):
            pad += np.sin(2 * np.pi * f * d * time + 0.8 * np.sin(2 * np.pi * 0.11 * d * time))
    swell = np.interp(time / BAR, [0, 3, 4, 11, 13, 15.6, 16, 23, 24.5], [0, 1, 0.45, 0.45, 1, 1.2, 0.4, 0.4, 0])
    pad *= 0.022 * swell

    riser = _filter(rng.standard_normal(n), 1_200, 9_000)
    riser *= 0.12 * np.interp(time / BAR, [13.5, 15.9, 16.0], [0, 1, 0], left=0, right=0) ** 2

    dry = drums + hats + (bass + wet * 0.8 + pad) * duck + riser + claps * 0.6
    space = _reverb(wet * 0.8 + claps * 0.5 + pad * 0.8 + hats * 0.12, 2.4, seed=11)
    mix = dry[:, None] + 0.4 * space * duck[:, None] ** 0.5
    fade = np.interp(time, [0, 0.05, BARS * BAR, total], [0, 1, 1, 0])
    mix = np.tanh(mix * 1.1 * fade[:, None])
    return (mix / np.max(np.abs(mix)) * 0.92).astype(np.float32)


# Where each part of ``test:phrases`` begins, and where the last one ends, in seconds
PHRASES = {"sparse": 0.0, "dense": 12.0, "hush": 26.0, "full": 33.0, "end": 46.0}
_DRUM_HITS = (13.0, 15.7, 17.2, 20.6, 22.3, 24.9, 33.0, 34.9, 36.2, 39.5, 41.1, 44.0)  # never a steady pulse


def _phrases() -> np.ndarray:
    """Four parts told apart by density, register and loudness instead of by a kick. 48 seconds."""
    rng = np.random.default_rng(19)
    total = PHRASES["end"] + 2.0
    n = int(total * SR)
    time = np.arange(n) / SR
    scale = (220.0, 246.9, 293.7, 329.6, 392.0, 440.0, 493.9, 587.3, 659.3, 784.0)

    def pluck(note: float, seconds: float) -> np.ndarray:
        s = _tone(seconds)
        partials = sum(np.sin(2 * np.pi * note * k * s) * np.exp(-s * (2.0 + 1.6 * k)) / k for k in range(1, 7))
        return partials * np.minimum(s / 0.004, 1.0)

    plucks = np.zeros(n)
    # Seconds between notes in each part, and how loud they are
    for start, end, gap, gain in ((0.5, 12, 1.3, 0.22), (12, 26, 0.24, 0.17), (27, 33, 2.4, 0.13), (33, 46, 0.17, 0.2)):
        at = float(start)
        step = 0
        while at < end:
            step += int(rng.integers(-2, 4))
            _add(plucks, pluck(scale[step % len(scale)], 1.6), at, gain * (0.6 + 0.4 * rng.random()))
            at += gap * (0.7 + 0.6 * rng.random())

    s = _tone(0.9)
    drum = np.sin(2 * np.pi * (52 * s + 1.6 * (1 - np.exp(-s / 0.03)))) * np.exp(-s / 0.22)
    drums = np.zeros(n)
    for at in _DRUM_HITS:
        _add(drums, drum, at, 0.6)

    held = np.zeros(n)
    for note in (110.0, 165.0, 220.0, 329.6):
        for detune in (0.997, 1.003):
            held += sum(np.sin(2 * np.pi * note * detune * k * time) / k**1.5 for k in range(1, 5))
    held *= np.interp(time, [0, 6, 12, 19, 25, 27, 32, 38, 44, total], [0, 0.3, 0.2, 0.6, 0.3, 0.05, 0.25, 1, 0.8, 0])

    dry = plucks + drums + 0.035 * held
    mix = dry[:, None] + 0.35 * _reverb(plucks + 0.02 * held, 2.8, seed=23)
    fade = np.interp(time, [0, 0.05, PHRASES["end"], total], [0, 1, 1, 0])
    mix = np.tanh(mix * fade[:, None])
    return (mix / np.max(np.abs(mix)) * 0.92).astype(np.float32)


def _stereo(x: np.ndarray) -> np.ndarray:
    return np.repeat(x[:, None], 2, axis=1).astype(np.float32)


def _click120() -> np.ndarray:
    x = np.zeros(int(_SECONDS * SR))
    for start in range(0, len(x), SR // 2):
        x[start : start + SR // 1000] = 1.0
    return _stereo(x)


def _silence() -> np.ndarray:
    return _stereo(np.zeros(int(_SECONDS * SR)))


def _sweep() -> np.ndarray:
    low, high = 20.0, 16_000.0
    rate = np.log(high / low) / _SECONDS
    phase = 2 * np.pi * low * np.expm1(rate * _tone(_SECONDS)) / rate
    return _stereo(0.8 * np.sin(phase))


_SIGNALS: dict[str, Callable[[], np.ndarray]] = {
    "groove": _groove,
    "phrases": _phrases,
    "click120": _click120,
    "silence": _silence,
    "sweep": _sweep,
}
SIGNAL_NAMES = tuple(_SIGNALS)


def _cache_dir() -> Path:
    override = os.environ.get("OBLIQUE_CACHE_DIR")
    root = Path(override).expanduser() if override else Path.home() / ".cache" / "oblique"
    return root / "audio"


def ensure_test_audio(name: str) -> Path:
    """Return the path of a test signal, writing the WAV file on first use.

    Raises :class:`ValueError` for a name that is not one of the signals.
    """
    if name not in _SIGNALS:
        raise ValueError(f"Unknown test signal '{name}'. Choose from: {', '.join(_SIGNALS)}.")

    path = _cache_dir() / f"{name}.wav"
    if path.exists():
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    # Write beside the target and rename, so an interrupted run leaves no half-written file.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        partial = Path(tmp) / path.name
        sf.write(partial, _SIGNALS[name](), SR, subtype="PCM_16")
        os.replace(partial, path)
    return path
