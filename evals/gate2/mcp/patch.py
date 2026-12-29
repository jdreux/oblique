"""late_slot: a back wall for a late techno set, from built-in modules only.

With the kick: an ember corona around a dark horizon, and an amber wireframe cube opens in the
dark on every kick. Without the kick: slow ultraviolet strata. Run it with::

    oblique live projects.late_slot.patch --width 1920 --height 1080
    OBLIQUE_DEVICE=Digitakt oblique live projects.late_slot.patch --width 1920 --height 1080
"""

from __future__ import annotations

import math
import os
from pathlib import Path

from oblique.core.frame import current_frame
from oblique.core.live_api import controls, midi_map
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.core.media_module import AspectMode, MediaModule, MediaParams
from oblique.modules.effects.bloom_grade import BloomGradeModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams
from oblique.processing.audio_features import AudioFeatures


def _audio_input():
    device = os.environ.get("OBLIQUE_DEVICE")
    if device:
        from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput, audio_device_like

        return AudioDeviceInput(device_id=audio_device_like(device))
    return AudioFileInput(os.environ.get("OBLIQUE_TRACK") or str(ensure_test_audio("groove")), chunk_size=512)


def _drift(period: float, offset: float = 0.0) -> float:
    """A slow swing from 0 to 1, so that a long groove does not sit still."""
    return 0.5 + 0.5 * math.sin(2 * math.pi * current_frame().t / period + offset)


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = _audio_input()
    f = AudioFeatures(audio)

    def fresh() -> float:
        # 1 at a kick, then fading. 0 before the first kick.
        return math.exp(-7.0 * f.kick_age) if f.kick_count else 0.0

    umbra = UmbraModule(
        UmbraParams(
            width=width,
            height=height,
            audio=f,
            scene=lambda: 1.0 - f.groove,
            palette=lambda: 1.0 - f.groove,
            # Always wide: the cube only fits inside the dark of the wide shot.
            shot=0.0,
            flow=lambda: (0.55 + 0.45 * _drift(97.0)) * (0.65 + 0.35 * f.groove),
            trail=lambda: 0.65 + 0.35 * _drift(233.0, 2.0),
            intensity=0.8,
        )
    )
    # The kick: a wireframe cube in the dark of the horizon. It opens at the hit and falls away,
    # and feedback leaves the earlier sizes behind it, one inside another.
    cube = RotatingCube(
        RotatingCubeParams(
            width=width,
            height=height,
            speed=0.25,
            edge_width=lambda: 2.0 + 5.0 * fresh(),
            cube_size=lambda: 0.1 + 0.045 * fresh(),
            centroid=0.0,
            name="cube",
        )
    )
    # The cube is white, so it is multiplied by a one-colour image to keep the wall warm.
    amber = MediaModule(
        MediaParams(
            width=width,
            height=height,
            file_path=str(Path(__file__).with_name("amber.ppm")),
            aspect_mode=AspectMode.STRETCH,
        )
    )
    echo = (
        cube.mix(amber, amount=1.0, op=CompositeOp.MULTIPLY, name="tint")
        # At rest the level takes everything to black; a hit lets the cube through.
        .to(LevelModule, brightness=lambda: 0.85 * fresh() - 1.0, name="gate")
        .to(FeedbackModule, feedback_strength=0.6, name="tail")
    )
    hit = echo.mix(umbra, amount=1.0, op=CompositeOp.SCREEN, name="hit")
    # The break is held darker than the drop, so that it reads as calmer.
    grade = hit.to(BloomGradeModule, exposure=lambda: 0.45 + 0.25 * f.groove, bloom=0.5, name="grade")

    controls(grade, group="1 brightness")
    controls(umbra, group="2 intensity and flow")
    controls(hit, group="3 kick")
    midi_map(20, "grade.exposure")
    midi_map(21, "umbra.intensity")
    midi_map(22, "umbra.flow")
    midi_map(23, "hit.mix")

    return ObliquePatch(audio_output=audio, tick_callback=lambda t: grade)
