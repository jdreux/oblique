"""Build one patch per registered module, so that :func:`oblique.toolkit.catalog` can show it.

Every module is built with its default values. What it cannot do without is supplied here: the test
card for texture inputs, analysis of the audio for audio inputs, and a file for a file path.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
from collections.abc import Callable
from typing import Any

from oblique.assets.catalog_source import CatalogEncode, CatalogSource
from oblique.core.paths import resolve_asset_path
from oblique.core.registry import ModuleSpec, discover_modules
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, _get_params_class
from oblique.processing.audio_features import AudioFeatures
from oblique.processing.base_processing_operator import BaseProcessingOperator
from oblique.processing.fft_bands import FFTBands
from oblique.processing.normalized_amplitude import NormalizedAmplitudeOperator
from oblique.processing.spectral_centroid import SpectralCentroid

# Values that differ from the default, where the default would show nothing or take too long.
PREVIEW_VALUES: dict[str, dict[str, Any]] = {
    "BarrelDistortionModule": {"strength": 0.5},
    "BlurModule": {"blur_amount": 20.0},
    "LevelModule": {"contrast": 1.8, "gamma": 0.6},
    "MeshShroudModule": {"amplitude": 1.0},
    "ShapesModule": {"shape": "polygon", "count": 12, "spread": 0.028, "rotation": 5.0, "thickness_px": 3.5},
    "TransformModule": {"angle": 20.0, "scale": (0.75, 0.75)},
    "UmbraModule": {"sim_height": 270},
}
# Sources that draw linear light decoded from sRGB, which is shown encoded again.
_ENCODED_SOURCES = {"MediaModule"}
# Sizes of the band arrays in the shaders that do not have a num_bands value.
_BANDS = {"IkedaTinyBarcodeModule": 512, "MeshShroudModule": 64}


class _Band(BaseProcessingOperator[float]):
    """One band of an FFT, for a module that wants a number per part of itself."""

    def __init__(self, bands: FFTBands, index: int) -> None:
        self.bands, self.index = bands, index

    def compute(self, frame: Any) -> float:
        return self.bands.process()[self.index]


def module_specs() -> list[ModuleSpec]:
    """Every registered module, by name."""
    return sorted(discover_modules().values(), key=lambda spec: spec.name)


def _supply(field: str, required: bool, audio: AudioFileInput, bands: Callable[[], FFTBands]) -> Any:
    """What the preview gives the value *field*, or ``None`` to leave its default."""
    if field == "audio":
        return AudioFeatures(audio)
    if field == "audio_level" or (required and field == "amplitude"):
        return NormalizedAmplitudeOperator(audio)
    if not required:
        return None
    if field == "fft_bands":
        return bands()
    if field == "modulators":
        shared = FFTBands(audio, num_bands=5)
        return [_Band(shared, index) for index in range(5)]
    if field == "file_path":
        return str(resolve_asset_path("assets/catalog_image.png"))
    if field == "frag_shader_path":
        return "assets/catalog_shadertoy.frag"
    return None


def _constructor_arguments(module_cls: type, audio: AudioFileInput, bands: Callable[[], FFTBands]) -> dict[str, Any]:
    """The analysers that some modules take next to their params."""
    makers = {"band_levels_processor": bands, "spectral_centroid_processor": lambda: SpectralCentroid(audio)}
    wanted = list(inspect.signature(module_cls.__init__).parameters)[2:]  # after self and params
    return {name: makers[name]() for name in wanted if name in makers}


def preview_patch(name: str, width: int, height: int) -> Any:
    """A patch that shows the module *name*."""
    from oblique import ObliquePatch

    spec = discover_modules()[name]
    module_path, class_name = spec.module_class.rsplit(".", 1)
    module_cls = getattr(importlib.import_module(module_path), class_name)
    params_cls = _get_params_class(module_cls)
    values = PREVIEW_VALUES.get(name, {})

    audio = AudioFileInput(str(ensure_test_audio("groove")))
    fields = {field.name: field for field in dataclasses.fields(params_cls)}
    band_count = getattr(fields.get("num_bands"), "default", None) or _BANDS.get(name, 16)

    def bands() -> FFTBands:
        return FFTBands(audio, num_bands=band_count)

    kwargs: dict[str, Any] = {"width": width, "height": height, **values}
    textures = [param.name for param in spec.params if param.semantic == "texture"]
    size = BaseAVParams(width=width, height=height)
    linear = bool(textures) and (module_cls.expects_linear or spec.output == "linear")
    for param in spec.params:
        field = fields[param.name]
        required = field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
        if param.name in values:
            continue
        if param.name in textures:
            if param.name == textures[0]:
                kwargs[param.name] = CatalogSource(size, linear=linear)
            elif required:
                kwargs[param.name] = CatalogSource(size, variant=1, linear=linear)
            continue
        supplied = _supply(param.name, required, audio, bands)
        if supplied is not None:
            kwargs[param.name] = supplied

    extra = _constructor_arguments(module_cls, audio, bands)
    module: BaseAVModule = module_cls(params_cls(**kwargs), **extra)
    if (linear and spec.output == "linear") or name in _ENCODED_SOURCES:
        module = CatalogEncode(size, module)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: module)
