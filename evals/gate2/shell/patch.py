"""late_slot: the back wall for a late techno set.

A dark eclipse you look into, in embers and deep red while the kick runs, and cold
woven threads when it drops out. Every kick pushes the picture towards you.

Run it with the bundled test track, your own file, or a live input::

    oblique live projects.late_slot.patch --width 1920 --height 1080
    LATE_SLOT_TRACK=/path/to/set.wav oblique live projects.late_slot.patch
    LATE_SLOT_DEVICE=Digitakt oblique live projects.late_slot.patch
"""

from __future__ import annotations

import math
import os

from oblique.core.live_api import controls, midi_map
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.modules.effects.bloom_grade import BloomGradeModule
from oblique.modules.utility.transform import TransformModule
from oblique.processing.audio_features import AudioFeatures


def _audio_input() -> BaseAudioInput:
    device = os.environ.get("LATE_SLOT_DEVICE")
    if device:
        from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput, audio_device_like

        return AudioDeviceInput(device_id=audio_device_like(device))
    track = os.environ.get("LATE_SLOT_TRACK") or str(ensure_test_audio("groove"))
    return AudioFileInput(track, chunk_size=512)


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = _audio_input()
    f = AudioFeatures(audio)
    now = [0.0]  # the frame's time, set by the tick

    def drift(period: float) -> float:
        """A slow wave from -1 to 1. The periods below do not divide into each other."""
        return math.sin(2.0 * math.pi * now[0] / period)

    def drums() -> bool:
        return f.groove > 0.5

    def lattice() -> bool:
        """Every other drop is the lattice; in a long drop the two also trade every few minutes."""
        return (f.section % 4 == 3) != (now[0] % 420.0 > 300.0)

    def scene() -> float:
        if not drums():
            return 1.0  # strata: cold woven threads
        return 2.0 if lattice() else 0.0  # lattice of embers, or the eclipse

    def dye() -> float:
        if not drums():
            return 0.45  # calmer breakdown
        return 0.3 if lattice() else 0.85  # the lattice fills the wall, so it gets far less

    umbra = UmbraModule(
        UmbraParams(
            width=width,
            height=height,
            audio=f,
            scene=scene,
            # Wide and close trade every 32 kicks.
            shot=lambda: float((f.kick_count // 32) % 2),
            intensity=dye,
            flow=lambda: (0.8 if drums() else 0.55) + 0.2 * drift(233.0),
            trail=0.8,
            # Ember with drums. Without them -1, which is each scene's own (cold) palette.
            palette=lambda: 0.0 if drums() else -1.0,
        )
    )

    def kick_zoom() -> tuple[float, float]:
        # A scale below 1 samples a smaller area, so the picture jumps towards the viewer.
        s = 1.0 - 0.08 * f.kick
        return (s, s)

    punch = umbra.to(TransformModule, scale=kick_zoom, name="punch")
    out = punch.to(BloomGradeModule, exposure=0.85, bloom=0.5, grain=0.5, name="grade")

    controls(out, group="grade")
    controls(umbra, group="umbra")
    midi_map(20, "grade.exposure")
    midi_map(21, "umbra.intensity")
    midi_map(22, "umbra.trail")

    def tick(t: float):
        now[0] = t
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
