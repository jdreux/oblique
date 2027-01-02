"""The sound of Edge: eight tracks of sines, clicks and noise, laid out as a Digitakt sends them over USB.

So the patch hears this recording as it hears a machine: every track by its name. 128.6 BPM, where a sixteenth is
exactly 7 frames at 60 fps. The drone never stops, and the textures and the strings come and go over it::

    bars  0 to  4   drone, texture, then strings        0:00
    bars  4 to 12   kick, hats and rim, then the tom    0:07.5
    bars 12 to 16   drone and strings                   0:22.4
    bars 16 to 24   everything                          0:29.9
    bars 24 to 26   drone and strings                   0:44.8
    bars 26 to 34   everything, hats twice as dense     0:48.5
    bars 34 to 37   the last string                     1:03.5
"""

from __future__ import annotations

import math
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
TRACKS = ("kick", "hat", "rim", "tom", "drone", "texture", "string", "fx")  # on its tracks 1 to 8
PAN = {"hat": 0.35, "rim": -0.5, "texture": 0.3, "string": -0.15, "fx": 0.6}
VERSION = 2  # raise it when the sound changes, so that no stale file is played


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
    s = _span(0.02)
    hat = np.diff(rng.uniform(-1, 1, len(s) + 1)) * np.exp(-s / 0.0045)
    s = _span(0.05)
    rim = np.sin(2 * np.pi * 1_720 * s) * np.sign(np.sin(2 * np.pi * 467 * s)) * np.exp(-s / 0.011) * _gate(s)
    s = _span(0.22)
    tom = np.sin(2 * np.pi * (88 * s + 0.9 * (1 - np.exp(-s / 0.03)))) * np.exp(-s / 0.06) * _gate(s)
    tom += 0.12 * rng.uniform(-1, 1, len(s)) * np.exp(-s / 0.03)

    for bar in range(BARS - 3):
        start, drums, full = bar * BAR, has_drums(bar), bar >= 26
        for step in range(16):
            at = start + step * STEP
            if drums and step % 4 == 0:
                add("kick", kick, at, 0.8)
            if drums and (step % 4 == 2 or (full and step % 2)):
                add("hat", hat, at, 0.3 if step % 4 == 2 else 0.14)
            if drums and step == (3, 10, 6, 3)[bar % 4]:
                for echo in range(5):  # a delay of three sixteenths
                    add("rim", rim, at + 3 * echo * STEP, 0.45 * 0.6**echo)
            if drums and bar >= 8 and step in ((6, 13) if bar % 2 else (13,)):
                add("tom", tom, at, 0.2)
            # Stutters that end a phrase
            if (bar % 4 == 3 or (full and bar % 2)) and step >= 12:
                for k in range(4):
                    length = STEP / 4 * (0.3 + 0.6 * rng.random())
                    add("fx", _sine(float(rng.choice([392.0, 1_174.7, 2_637.0])), length), at + k * STEP / 4, 0.2)
        if 1 <= bar and not 22 <= bar < 24:
            # Grains of noise, thick and thin over two bars
            for _ in range(70):
                at, length = rng.random() * BAR, 0.004 + 0.03 * rng.random()
                grain = np.cumsum(rng.uniform(-1, 1, int(length * SR)))
                thick = math.sin(math.pi * (bar % 2 + at / BAR) / 2) ** 2
                add("texture", (grain - grain.mean()) * np.hanning(len(grain)), start + at, 0.03 * thick)

    s = _span(BARS * BAR)
    wah = 0.5 - 0.5 * np.cos(2 * np.pi * s / (4 * BAR))  # opens and closes over four bars
    drone = np.sin(2 * np.pi * 65.4 * s) + wah * (
        0.6 * np.sin(2 * np.pi * 130.9 * s) + 0.3 * np.sin(2 * np.pi * 196.5 * s)
    )
    add(
        "drone",
        drone * (0.35 + 0.65 * wah) * np.clip(s / BAR, 0, 1) * np.clip((36 * BAR - s) / (3 * BAR), 0, 1),
        0.0,
        0.16,
    )

    for first, bars in ((2, 3), (8, 3), (12, 4), (19, 4), (24, 2), (28, 3), (31, 3), (34, 3)):
        s = _span(bars * BAR)
        bow = np.minimum(1 - np.exp(-s / 0.5), np.clip((s[-1] - s) / 0.9, 0, 1))
        for hz in (130.8, 261.6, 311.1) if first % 3 else (130.8, 196.0, 392.0):
            for partial in range(1, 7):
                # Each partial swells at its own pace
                swell = 0.6 + 0.4 * np.sin(2 * np.pi * s * (0.11 + 0.05 * partial) + partial)
                add("string", np.sin(2 * np.pi * hz * partial * s) * bow * swell / partial, first * BAR, 0.05)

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
