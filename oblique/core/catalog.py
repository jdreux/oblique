"""Build one patch per registered module, so that :func:`oblique.toolkit.catalog` can show it.

Every module is built with its default values. What it cannot do without is supplied here: the test
card for texture inputs, analysis of the audio for audio inputs, and a file for a file path.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
from collections.abc import Callable, Collection
from typing import Any

from oblique.assets.catalog_source import CatalogEncode, CatalogSource
from oblique.core.paths import resolve_asset_path
from oblique.core.registry import ModuleSpec, discover_modules
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, _get_params_class
from oblique.processing.audio_features import AudioFeatures
from oblique.processing.base_processing_operator import BaseProcessingOperator
from oblique.processing.fft_bands import FFTBands
from oblique.processing.normalized_amplitude import NormalizedAmplitudeOperator
from oblique.processing.spectral_centroid import SpectralCentroid

# Values that differ from the default, where the default would show nothing or take too long.
_CORNERS = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
_CAGE = [(*a, *b, 5.0, 1.0) for a in _CORNERS for b in _CORNERS if a < b and sum(p != q for p, q in zip(a, b)) == 1]
PREVIEW_VALUES: dict[str, dict[str, Any]] = {
    "BarrelDistortionModule": {"strength": 0.5},
    "BitsModule": {"strips": 8, "depth": 6},
    "BlurModule": {"blur_amount": 20.0},
    "FieldModule": {"kind": "vein", "warp": 0.4},
    "FiguresModule": {"cell": (40.0, 28.0)},
    "FramingModule": {"zoom": 1.8, "look_at": (0.2, 0.1), "place": (-0.3, 0.0), "angle": 15.0},
    "FrontsModule": {"ages": [0.1, 0.45], "rest": 0.05, "intensity": 3.0},
    "GrowthModule": {"speed": 30.0, "rows": 180},
    "LevelModule": {"contrast": 1.8, "gamma": 0.6},
    "MeshShroudModule": {"amplitude": 1.0},
    "MatteModule": {"level": 0.4, "edge": 1.5},
    "RatioModule": {"share": 1.0, "cell": (4.0, 4.0), "gap": (0.0, 0.0), "offset": 9},
    "ReadoutModule": {"hits": 1, "rise": 0.0, "line": 4},
    "ShapesModule": {"shape": "polygon", "count": 12, "spread": 0.028, "rotation": 5.0, "thickness_px": 3.5},
    "StrokesModule": {"strokes": _CAGE, "distance": 4.5, "orbit": 28.0, "tilt": 22.0, "haze": 0.5},
    "TearModule": {"amount": 0.25, "share": 0.5, "split": 0.02},
    "TransformModule": {"angle": 20.0, "scale": (0.75, 0.75)},
    "UmbraModule": {"sim_height": 270},
    "WaterModule": {"drops": [0.7], "horizon": 0.0},
}
# Sources that draw linear light decoded from sRGB, which is shown encoded again.
_ENCODED_SOURCES = {"MediaModule"}
# Sizes of the band arrays in the shaders that do not have a num_bands value.
_BANDS = {"MeshShroudModule": 64}


# Values without a default that _supply finds something for in the sound.
SUPPLIED = {"amplitude", "audio", "audio_level", "fft_bands", "modulators"}


class _Band(BaseProcessingOperator[float]):
    """One band of an FFT, for a module that wants a number per part of itself."""

    def __init__(self, bands: FFTBands, index: int) -> None:
        self.bands, self.index = bands, index

    def compute(self, frame: Any) -> float:
        return self.bands.process()[self.index]


def module_specs() -> list[ModuleSpec]:
    """Every registered module, by name."""
    return sorted(discover_modules().values(), key=lambda spec: spec.name)


def _supply(field: str, required: bool, audio: BaseAudioInput, bands: Callable[[], FFTBands]) -> Any:
    """What the preview gives the value *field*, or ``None`` to leave its default."""
    if field == "audio":
        return AudioFeatures(audio)
    if field == "audio_level" or (required and field == "amplitude"):
        return NormalizedAmplitudeOperator(audio)
    if not required:
        return None
    if field == "audio_input":
        return audio
    if field == "levels":
        features = AudioFeatures(audio)
        return lambda: features.spectrum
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


def _constructor_arguments(module_cls: type, audio: BaseAudioInput, bands: Callable[[], FFTBands]) -> dict[str, Any]:
    """The analysers that some modules take next to their params."""
    makers = {"band_levels_processor": bands, "spectral_centroid_processor": lambda: SpectralCentroid(audio)}
    wanted = list(inspect.signature(module_cls.__init__).parameters)[2:]  # after self and params
    return {name: makers[name]() for name in wanted if name in makers}


def _bands(params_cls: type, name: str, audio: BaseAudioInput) -> Callable[[], FFTBands]:
    """Makes the bands of *audio*, as many as the module *name* draws."""
    fields = {field.name: field for field in dataclasses.fields(params_cls)}
    count = getattr(fields.get("num_bands"), "default", None) or _BANDS.get(name, 16)
    return lambda: FFTBands(audio, num_bands=count)


def _is_required(field: dataclasses.Field) -> bool:
    return field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING


def supply_sound(spec: ModuleSpec, params_cls: type, audio: BaseAudioInput, given: Collection[str]) -> dict[str, Any]:
    """What a module of *spec* must hear, from *audio*: the values that are not *given*."""
    bands, found = _bands(params_cls, spec.name, audio), {}
    for field in dataclasses.fields(params_cls):
        if field.name in SUPPLIED and field.name not in given:
            value = _supply(field.name, _is_required(field), audio, bands)
            if value is not None:
                found[field.name] = value
    return found


def analysers(module_cls: type, params_cls: type, name: str, audio: BaseAudioInput) -> dict[str, Any]:
    """The analysers of *audio* that the module *name* takes next to its params."""
    return _constructor_arguments(module_cls, audio, _bands(params_cls, name, audio))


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
    bands = _bands(params_cls, name, audio)

    kwargs: dict[str, Any] = {"width": width, "height": height, **values}
    textures = [param.name for param in spec.params if param.semantic == "texture"]
    size = BaseAVParams(width=width, height=height)
    linear = bool(textures) and (module_cls.expects_linear or spec.output == "linear")
    for param in spec.params:
        field = fields[param.name]
        required = _is_required(field)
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
