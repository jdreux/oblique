"""The sound of Edge: eight tracks of sines, clicks and noise, laid out as a Digitakt sends them over USB.

So the patch hears this recording as it hears a machine: every track by its name. 128.6 BPM, where a sixteenth is
exactly 7 frames at 60 fps::

    bars  0 to  4   tones and ticks                0:00
    bars  4 to 12   kick, hats, then bass, snare   0:07.5
    bars 12 to 16   tones alone                    0:22.4
    bars 16 to 24   everything                     0:29.9
    bars 24 to 26   tones alone                    0:44.8
    bars 26 to 34   everything, twice as dense     0:48.5
    bars 34 to 37   the last tone                  1:03.5
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from oblique.inputs.device.elektron.machines import get_machine

SR = 44_100
STEP = 7 / 60
BPM = 15 / STEP
BAR = 16 * STEP
BARS = 37
MACHINE = "digitakt"
TRACKS = ("kick", "snare", "hats", "perc", "bass", "tone")  # on its tracks 1 to 6
PAN = {"hats": 0.35, "perc": -0.5, "tone": 0.15}
VERSION = 1  # raise it when the sound changes, so that no stale file is played


def has_drums(bar: int) -> bool:
    return 4 <= bar < 12 or 16 <= bar < 24 or 26 <= bar < 34


def _span(seconds: float) -> np.ndarray:
    return np.arange(int(round(seconds * SR))) / SR


def _gate(s: np.ndarray, edge: float = 0.0005) -> np.ndarray:
    """On and off almost at once, but without a click of its own."""
    return np.clip(np.minimum(s, s[-1] - s) / edge, 0.0, 1.0)


def _sine(hz: float, seconds: float, fall: float = 0.0, edge: float = 0.001) -> np.ndarray:
    s = _span(seconds)
    return np.sin(2 * np.pi * hz * s) * np.exp(-s * fall) * _gate(s, edge)


def synthesise() -> np.ndarray:  # noqa: C901
    """Every input of the machine: the mix on the first two, then its tracks."""
    rng = np.random.default_rng(58)
    parts = {name: np.zeros(int(round(BARS * BAR * SR))) for name in TRACKS}

    def add(name: str, sound: np.ndarray, at: float, gain: float) -> None:
        start = int(round(at * SR))
        end = min(start + len(sound), len(parts[name]))
        parts[name][start:end] += sound[: end - start] * gain

    s = _span(0.3)
    kick = np.tanh(1.8 * np.sin(2 * np.pi * (46 * s + 2.9 * (1 - np.exp(-s / 0.016)))) * np.exp(-s / 0.11) * _gate(s))
    s = _span(0.12)
    snare = (
        0.7 * rng.uniform(-1, 1, len(s)) * np.exp(-s / 0.028) + np.sin(2 * np.pi * 196 * s) * np.exp(-s / 0.03)
    ) * _gate(s)
    s = _span(0.02)
    hat = np.diff(rng.uniform(-1, 1, len(s) + 1)) * np.exp(-s / 0.0045)
    click = _sine(3_520.0, 0.004, 900.0, 0.0001)

    for bar in range(BARS - 1):
        start, drums, full = bar * BAR, has_drums(bar), bar >= 26
        for step in range(16):
            at, place = start + step * STEP, bar * 16 + step
            if drums:
                if step % 4 == 0:
                    add("kick", kick, at, 0.8)
                if step % 8 == 4 and bar >= 8:
                    add("snare", snare, at, 0.42)
                if step % 4 == 2 or (full and step % 2):
                    add("hats", hat, at, 0.3 if step % 4 == 2 else 0.14)
                if bar >= 8 and step in ((3, 6, 11, 14) if bar % 2 else (3, 11)):
                    hz = (55.0, 55.0, 82.4, 65.4)[(bar // 2 + step) % 4]
                    add("bass", np.tanh(1.5 * _sine(hz, 1.7 * STEP, 3.0)), at, 0.5)
            elif 1 <= bar < 34 and place % 6 == 0:
                add("hats", hat, at, 0.14)
            # Clicks of 5 against the 16. In the densest part every eighth bar step is a burst
            if bar >= 6 and drums and place % 5 == 0:
                add("perc", click, at, 0.4)
            if full and bar % 2 and step >= 14:
                for k in range(4):
                    add("perc", click, at + k * STEP / 4, 0.3)
        if not drums:
            for hz, gain in ((220.0, 0.12), (221.5, 0.12), (1_760.0, 0.03)):
                add("tone", _sine(hz, BAR, edge=0.03), start, gain)
        else:
            for k, step in enumerate((1, 6, 9, 13)):
                hz = (220.0, 330.0, 440.0, 880.0, 261.6)[(k + bar) % 5] * (2 if full and k % 2 else 1)
                add("tone", _sine(hz, STEP * (1 + k % 3)), start + step * STEP, 0.16)
    last = _span(3 * BAR)
    add("tone", np.sin(2 * np.pi * 110.0 * last) * np.exp(-last / 1.6) * _gate(last, 0.002), 34 * BAR, 0.35)

    mix = np.zeros((len(parts["kick"]), 2))
    for name, sound in parts.items():
        pan = PAN.get(name, 0.0)
        mix += sound[:, None] * np.array([min(1.0, 1.0 - pan), min(1.0, 1.0 + pan)])
    mix = np.tanh(1.25 * mix)
    machine = get_machine(MACHINE)
    out = np.zeros((len(mix), machine.inputs), dtype=np.float32)
    out[:, :2] = mix / np.abs(mix).max() * 0.85
    for number, name in enumerate(TRACKS, start=1):
        out[:, machine.find(f"track {number}").inputs[0]] = parts[name]
    return out


def ensure_track() -> Path:
    """The path of the recording, written on first use beside Oblique's other cached audio."""
    root = os.environ.get("OBLIQUE_CACHE_DIR")
    folder = (Path(root).expanduser() if root else Path.home() / ".cache" / "oblique") / "audio"
    path = folder / f"edge-{VERSION}.wav"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            partial = Path(tmp) / path.name
            sf.write(partial, synthesise(), SR, subtype="PCM_16")
            os.replace(partial, path)
    return path
