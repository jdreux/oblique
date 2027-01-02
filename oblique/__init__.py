"""Oblique, a shader-driven audiovisual synthesizer.

The names a patch author needs are importable from here. Each is loaded on first use, so
importing ``oblique`` or one of its submodules does not pull in the graphics or audio stack.
"""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from oblique.core.live_api import controls, midi_map, slider
    from oblique.core.oblique_patch import ObliquePatch
    from oblique.core.params import param
    from oblique.core.registry import oblique_module
    from oblique.core.scenes import Scene, go
    from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput
    from oblique.inputs.audio.core.audio_file_input import AudioFileInput
    from oblique.inputs.device.elektron.machine_input import elektron
    from oblique.modules.composition.composite_module import CompositeOp
    from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, TexturePass
    from oblique.processing.audio_features import AudioFeatures
    from oblique.processing.beat_clock import BeatClock
    from oblique.processing.hits import Hits
    from oblique.processing.motion import Ease, breath, ramp, smooth
    from oblique.processing.score import Score

_EXPORTS = {
    "AudioDeviceInput": "oblique.inputs.audio.core.audio_device_input",
    "AudioFeatures": "oblique.processing.audio_features",
    "AudioFileInput": "oblique.inputs.audio.core.audio_file_input",
    "BaseAVModule": "oblique.modules.core.base_av_module",
    "BaseAVParams": "oblique.modules.core.base_av_module",
    "BeatClock": "oblique.processing.beat_clock",
    "CompositeOp": "oblique.modules.composition.composite_module",
    "Ease": "oblique.processing.motion",
    "Hits": "oblique.processing.hits",
    "ObliquePatch": "oblique.core.oblique_patch",
    "Scene": "oblique.core.scenes",
    "Score": "oblique.processing.score",
    "TexturePass": "oblique.modules.core.base_av_module",
    "breath": "oblique.processing.motion",
    "controls": "oblique.core.live_api",
    "elektron": "oblique.inputs.device.elektron.machine_input",
    "go": "oblique.core.scenes",
    "midi_map": "oblique.core.live_api",
    "oblique_module": "oblique.core.registry",
    "param": "oblique.core.params",
    "ramp": "oblique.processing.motion",
    "slider": "oblique.core.live_api",
    "smooth": "oblique.processing.motion",
}

__all__ = [
    "AudioDeviceInput",
    "AudioFeatures",
    "AudioFileInput",
    "BaseAVModule",
    "BaseAVParams",
    "BeatClock",
    "CompositeOp",
    "Ease",
    "Hits",
    "ObliquePatch",
    "Scene",
    "Score",
    "TexturePass",
    "breath",
    "controls",
    "elektron",
    "go",
    "midi_map",
    "oblique_module",
    "param",
    "ramp",
    "slider",
    "smooth",
]


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module 'oblique' has no attribute '{name}'")
    value = getattr(import_module(_EXPORTS[name]), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
