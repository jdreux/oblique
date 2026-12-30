"""The soundtrack the three pieces share: an original dub techno track, synthesised on first use.

120 BPM, 36 bars, 72 seconds and a tail::

    bars  0 to  8   intro: chords, hiss, a distant pulse        0:00
    bars  8 to 18   first drop: kick, sub, hats                 0:16
    bars 18 to 24   breakdown: chords open up, no kick          0:36
    bars 24 to 34   second drop: everything, brighter chords    0:48
    bars 34 to 36   outro: the echoes run out                   1:08

Set ``TRIPTYCH_TRACK`` to an audio file to play the pieces to other music, or ``TRIPTYCH_DEVICE`` to
the name of an audio input to play them live.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

SR = 44_100
BEAT = 0.5  # seconds, so 120 BPM
BAR = 4 * BEAT
STEP = BEAT / 4
BARS = 36
TAIL = 2.0
VERSION = 1  # raise it when the sound changes, so that no stale file is played


def _filter(x: np.ndarray, low: float, high: float, order: int = 4) -> np.ndarray:
    f = np.fft.rfftfreq(len(x), 1 / SR)
    gain = 1.0 / np.sqrt(1.0 + (f / high) ** (2 * order))
    if low > 0:
        gain *= 1.0 - 1.0 / (1.0 + (f / low) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


def _reverb(x: np.ndarray, seconds: float, rng: np.random.Generator, high: float) -> np.ndarray:
    n = int(seconds * SR)
    size = len(x) + n
    fall = np.exp(-6.0 * np.arange(n) / n)
    sides = []
    for _ in range(2):
        ir = _filter(rng.standard_normal(n) * fall, 220, high)
        ir /= np.sqrt(np.sum(ir**2))
        sides.append(np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)])
    return np.stack(sides, axis=1)


def _add(track: np.ndarray, sound: np.ndarray, at: float, gain: float) -> None:
    start = int(round(at * SR))
    end = min(start + len(sound), len(track))
    if start < end:
        track[start:end] += sound[: end - start] * gain


def _ramp(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def has_kick(bar: int) -> bool:
    return 8 <= bar < 18 or 24 <= bar < 34


def _chord(notes: tuple[float, ...], cutoff: float, seconds: float = 0.5) -> np.ndarray:
    s = _ramp(seconds)
    saw = sum(2 * ((f * d * s + 0.37 * i) % 1) - 1 for i, f in enumerate(notes) for d in (0.995, 1.0, 1.006))
    soft = _filter(saw, 140, cutoff, 2) * np.exp(-s / 0.13)
    return soft * np.minimum(1.0, s / 0.004)


def synthesise() -> np.ndarray:  # noqa: C901
    """The whole track, stereo, float."""
    rng = np.random.default_rng(23)
    n = int((BARS * BAR + TAIL) * SR)
    time = np.arange(n) / SR
    bars = time / BAR

    s = _ramp(0.5)
    kick = np.sin(2 * np.pi * (45 * s + 95 * 0.03 * (1 - np.exp(-s / 0.03)))) * np.exp(-s / 0.17)
    kick = np.tanh(1.6 * kick + 0.12 * _filter(rng.standard_normal(len(s)), 900, 4_000) * np.exp(-s / 0.004))
    s = _ramp(0.3)
    hat = _filter(rng.standard_normal(len(s)), 7_000, 14_000) * np.exp(-s / 0.022)
    open_hat = _filter(rng.standard_normal(len(s)), 5_500, 12_000) * np.exp(-s / 0.075)
    rim = _filter(rng.standard_normal(len(s)), 700, 3_200) * np.exp(-s / 0.03)

    drums, hats, rims, sub, stabs = (np.zeros(n) for _ in range(5))
    duck = np.ones(n)
    # F minor 9, then the same hand a step lower
    chords = [(174.6, 207.7, 261.6, 311.1, 392.0), (155.6, 185.0, 233.1, 277.2, 349.2)]
    for bar in range(BARS):
        start, full = bar * BAR, bar >= 24
        for step in range(16):
            at = start + step * STEP
            if has_kick(bar) and step % 4 == 0:
                _add(drums, kick, at, 0.68)
                i = int(round(at * SR))
                m = min(int(0.32 * SR), n - i)
                duck[i : i + m] = np.linspace(0.12, 1.0, m) ** 0.8
            if has_kick(bar) and step in ((3, 6, 11, 14) if bar % 2 else (3, 6, 10)):
                b = _ramp(0.3)
                note = 43.65 if bar % 4 < 2 else 38.9
                _add(sub, np.tanh(1.4 * np.sin(2 * np.pi * note * b)) * np.exp(-b / 0.16), at, 0.3)
            if (has_kick(bar) and bar >= 10) and (step % 4 == 2):
                _add(hats, open_hat, at, 0.24 if full else 0.17)
            if has_kick(bar) and full and step % 2 == 1:
                _add(hats, hat, at, 0.09 + 0.1 * rng.random())
            if (bar >= 12 and has_kick(bar)) and step in (4, 12):
                _add(rims, rim, at, 0.4)
        if bar < 34:
            # The filter opens over the intro, again and further over the breakdown, and stays open
            cutoff = float(np.interp(bar, [0, 8, 9, 17, 18, 24, 25, 33], [380, 1100, 800, 1400, 900, 3200, 2200, 2800]))
            for step, gain in ((2, 1.0), (9, 0.7)) if bar % 2 == 0 else ((2, 1.0), (7, 0.5), (12, 0.7)):
                _add(stabs, _chord(chords[(bar // 4) % 2], cutoff), start + step * STEP, 0.17 * gain)

    # The dub: a dotted eighth delay that darkens as it repeats
    echo = int(3 * STEP * SR)
    wet, repeat = stabs.copy(), stabs
    for k in range(1, 9):
        repeat = _filter(repeat, 200, 2_600 * 0.86**k + 300, 1)
        wet[echo * k :] += repeat[: n - echo * k] * 0.68**k

    pad = np.zeros(n)
    for f in (87.3, 130.8, 174.6, 207.7):
        for d in (0.997, 1.004):
            pad += np.sin(2 * np.pi * f * d * time + 0.9 * np.sin(2 * np.pi * 0.07 * d * time))
    pad *= 0.036 * np.interp(bars, [0, 5, 8, 17, 21, 23.8, 24, 33, 36], [0.2, 1, 0.5, 0.5, 1.3, 1.5, 0.5, 0.5, 0])
    hiss = _filter(rng.standard_normal(n), 1_500, 7_000, 2) * 0.012
    crackle = np.zeros(n)
    crackle[rng.integers(0, n, 520)] = rng.uniform(0.1, 0.5, 520)
    crackle = _filter(crackle, 900, 6_000, 2)
    rise = _filter(rng.standard_normal(n), 900, 7_000, 2)
    rise *= 0.1 * np.interp(bars, [21, 23.9, 24], [0, 1, 0], left=0, right=0) ** 2

    dry = drums + sub * duck + hats + rims * 0.6 + (wet * 0.9 + pad + hiss) * duck + crackle * 0.35 + rise
    space = _reverb(wet + rims * 0.7 + pad * 0.6 + hats * 0.15, 3.2, rng, 4_500)
    mix = dry[:, None] + 0.5 * space * duck[:, None] ** 0.6
    fade = np.interp(time, [0, 3.0, BARS * BAR, BARS * BAR + TAIL], [0, 1, 1, 0])
    mix = np.tanh(1.25 * mix * fade[:, None])
    return (mix / np.max(np.abs(mix)) * 0.92).astype(np.float32)


def ensure_track() -> Path:
    """The path of the track, written on first use beside Oblique's other cached audio."""
    root = os.environ.get("OBLIQUE_CACHE_DIR")
    folder = (Path(root).expanduser() if root else Path.home() / ".cache" / "oblique") / "audio"
    path = folder / f"triptych-{VERSION}.wav"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            partial = Path(tmp) / path.name
            sf.write(partial, synthesise(), SR, subtype="PCM_16")
            os.replace(partial, path)
    return path


def audio_input() -> BaseAudioInput:
    """The track, or what ``TRIPTYCH_DEVICE`` or ``TRIPTYCH_TRACK`` names."""
    device = os.environ.get("TRIPTYCH_DEVICE")
    if device:
        from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput, audio_device_like

        return AudioDeviceInput(device_id=audio_device_like(device))
    return AudioFileInput(os.environ.get("TRIPTYCH_TRACK") or str(ensure_track()), chunk_size=512)
