"""The sound of the four studies: sines, clicks and noise, synthesised on first use.

112.5 BPM, so that a sixteenth is exactly 8 frames at 60 fps::

    bars  0 to  4   a high sine, and clicks that thicken     0:00
    bars  4 to 10   kick, clicks, noise                      0:08.5
    bars 10 to 12   sines alone                              0:21.3
    bars 12 to 18   everything, twice as dense               0:25.6

Set ``PRECISE_TRACK`` to an audio file to play the studies to other music, or ``PRECISE_DEVICE`` to the
name of an audio input to play them live.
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
BPM = 112.5
BEAT = 60.0 / BPM
STEP = BEAT / 4
BAR = 4 * BEAT
BARS = 18
VERSION = 1  # raise it when the sound changes, so that no stale file is played


def has_kick(bar: int) -> bool:
    return 4 <= bar < 10 or 12 <= bar < 18


def _span(seconds: float) -> np.ndarray:
    return np.arange(int(round(seconds * SR))) / SR


def _gate(s: np.ndarray, edge: float = 0.0004) -> np.ndarray:
    """On and off almost at once, but without a click of its own."""
    return np.minimum(1.0, np.minimum(s, s[-1] - s) / edge)


def _add(track: np.ndarray, sound: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
    start = int(round(at * SR))
    end = min(start + len(sound), len(track))
    if start < end:
        sides = np.array([min(1.0, 1.0 - pan), min(1.0, 1.0 + pan)])
        track[start:end] += sound[: end - start, None] * gain * sides


def synthesise() -> np.ndarray:  # noqa: C901
    """The whole track, stereo, float."""
    rng = np.random.default_rng(41)
    track = np.zeros((int(round(BARS * BAR * SR)), 2))

    s = _span(0.34)
    kick = np.sin(2 * np.pi * (43 * s + 150 * 0.018 * (1 - np.exp(-s / 0.018)))) * np.exp(-s / 0.13) * _gate(s)
    kick = np.tanh(1.7 * kick)
    s = _span(0.0016)
    click = np.sin(2 * np.pi * 3_100 * s) * np.exp(-s / 0.0005)
    s = _span(STEP * 0.5)
    noise = rng.uniform(-1.0, 1.0, len(s)) * _gate(s)
    s = _span(0.012)
    tick = rng.uniform(-1.0, 1.0, len(s)) * np.exp(-s / 0.003)

    for bar in range(BARS):
        start, full, drums = bar * BAR, bar >= 12, has_kick(bar)
        for step in range(16):
            at = start + step * STEP
            if drums and step % 4 == 0:
                _add(track, kick, at, 0.62)
            if drums and full and bar % 2 and step in (7, 14):
                _add(track, kick, at, 0.42)
            if drums and step % 8 == 4:
                _add(track, noise, at, 0.16)
            # Clicks: a pattern of 5 and one of 7 against the 16, one on each side
            place = bar * 16 + step
            if bar >= 1 and not 10 <= bar < 12:
                if place % 5 == 0:
                    _add(track, click, at, 0.5, -0.8)
                if place % 7 == 0:
                    _add(track, click, at, 0.5, 0.8)
            if drums and step % 4 == 2:
                _add(track, tick, at, 0.3)
            if full and step % 2:
                _add(track, tick, at, 0.13, 0.5 if step % 4 == 1 else -0.5)
                if step in (3, 11):
                    for k in range(4):
                        _add(track, click, at + k * STEP / 4, 0.32, (-0.9, 0.9)[k % 2])
        # Short pure tones on the grid; held ones where the drums rest
        rest = 10 <= bar < 12
        if rest or bar < 4:
            s = _span(BAR)
            for f, pan, gain in ((1_760.0, -0.5, 0.035), (1_764.0, 0.5, 0.035), (110.0, 0.0, 0.12 if rest else 0.05)):
                _add(track, np.sin(2 * np.pi * f * s) * _gate(s, 0.004), start, gain, pan)
        if drums:
            tones = (110.0, 220.0, 110.0, 440.0, 165.0, 880.0)
            for k, step in enumerate((1, 3, 6, 9, 11, 14)):
                s = _span(STEP * (1 if k % 2 else 2))
                f = tones[(k + bar) % 6] * (2 if full and k % 3 == 0 else 1)
                _add(track, np.sin(2 * np.pi * f * s) * _gate(s, 0.001), start + step * STEP, 0.13, (-0.4, 0.4)[k % 2])

    track = np.tanh(1.2 * track)
    return (track / np.abs(track).max() * 0.85).astype(np.float32)


def ensure_track() -> Path:
    """The path of the track, written on first use beside Oblique's other cached audio."""
    root = os.environ.get("OBLIQUE_CACHE_DIR")
    folder = (Path(root).expanduser() if root else Path.home() / ".cache" / "oblique") / "audio"
    path = folder / f"precise-{VERSION}.wav"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            partial = Path(tmp) / path.name
            sf.write(partial, synthesise(), SR, subtype="PCM_16")
            os.replace(partial, path)
    return path


def audio_input() -> BaseAudioInput:
    """The track, or what ``PRECISE_DEVICE`` or ``PRECISE_TRACK`` names."""
    device = os.environ.get("PRECISE_DEVICE")
    if device:
        from oblique.inputs.audio.core.audio_device_input import audio_device_like

        return audio_device_like(device)
    return AudioFileInput(os.environ.get("PRECISE_TRACK") or str(ensure_track()), chunk_size=512)
