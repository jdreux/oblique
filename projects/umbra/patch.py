"""Umbra: a three-scene performance patch.

Run it with the bundled test track, your own file, or a live input::

    oblique live projects.umbra.patch --width 1920 --height 1080
    UMBRA_TRACK=/path/to/set.wav oblique live projects.umbra.patch
    UMBRA_DEVICE=Digitakt oblique live projects.umbra.patch

Left alone, scenes follow the music: strata while there is no kick, then corona
and lattice on alternate drops. The sliders in the live TUI override that.
"""

from __future__ import annotations

import os

from oblique.core.live_api import chart, controls, midi_map
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.modules.core.base_av_module import BaseAVModule
from oblique.modules.effects.bloom_grade import BloomGradeModule
from oblique.processing.audio_features import AudioFeatures


def _audio_input() -> BaseAudioInput:
    device = os.environ.get("UMBRA_DEVICE")
    if device:
        from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput, audio_device_like

        return AudioDeviceInput(device_id=audio_device_like(device))
    return AudioFileInput(os.environ.get("UMBRA_TRACK") or str(ensure_test_audio("groove")), chunk_size=512)


def build(width: int, height: int) -> tuple[ObliquePatch, UmbraParams]:
    """Build the patch, and return it with the parameters that hold a scene or shot."""
    audio = _audio_input()
    features = AudioFeatures(audio)

    umbra = UmbraModule(UmbraParams(width=width, height=height, audio=features))
    grade = umbra.to(BloomGradeModule, name="grade")

    controls(umbra, group="umbra")
    controls(grade, group="grade")
    for cc, key in enumerate(
        ("umbra.scene", "umbra.intensity", "umbra.flow", "umbra.trail", "umbra.palette", "grade.exposure"), start=20
    ):
        midi_map(cc, key)

    def tick(t: float) -> BaseAVModule:
        features.update(t)
        chart("kick", features.kick)
        chart("energy", features.energy)
        return grade

    return ObliquePatch(audio_output=audio, tick_callback=tick), umbra.params


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    return build(width, height)[0]
