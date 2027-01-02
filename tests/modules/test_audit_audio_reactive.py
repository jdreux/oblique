"""The module bar for the modules in oblique/modules/audio_reactive: see docs/module-audit.md.

Regenerate their golden frames with ``OBLIQUE_UPDATE_GOLDEN=1 pytest`` on this file.
"""

from __future__ import annotations

import os
from collections.abc import Callable

import numpy as np
import pytest
from PIL import Image

from oblique import AudioFileInput, BaseAVModule, ObliquePatch
from oblique.core import renderer as gl
from oblique.core.errors import collect_warnings
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.params import numeric_fields
from oblique.core.registry import discover_modules
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.band_lines import BandLines, BandLinesParams
from oblique.modules.audio_reactive.blue_back_n_gray import BlueBackNGrayModule, BlueBackNGrayParams
from oblique.modules.audio_reactive.grid_swap_module import GridSwapModule
from oblique.modules.audio_reactive.mesh_shroud import MeshShroudModule, MeshShroudParams
from oblique.modules.audio_reactive.noise_bars import NoiseBarsModule, NoiseBarsParams
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.processing.audio_features import AudioFeatures
from oblique.processing.fft_bands import FFTBands
from oblique.processing.normalized_amplitude import NormalizedAmplitudeOperator
from oblique.processing.spectral_centroid import SpectralCentroid
from oblique.testing import golden
from oblique.toolkit.check import _uniform_findings
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar, frames, lines


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


class Constant:
    """An analyser that always reads *value*."""

    def __init__(self, value) -> None:
        self.value = value

    def process(self):
        return self.value


def spectrum(count: int) -> Constant:
    return Constant([float(v) for v in 0.55 + 0.4 * np.sin(np.arange(count) * 0.7)])


def blue_back(w, h, **values):
    values = {"audio_level": 0.5, **values}
    return BlueBackNGrayModule(BlueBackNGrayParams(width=w, height=h, **values))


def grid_swap(w, h, **values):
    return lines(w, h).to(GridSwapModule, **values)


def noise_bars(w, h):
    return NoiseBarsModule(NoiseBarsParams(width=w, height=h))


def mesh(w, h, amplitude=1.0):
    return MeshShroudModule(MeshShroudParams(width=w, height=h, amplitude=amplitude, fft_bands=spectrum(64).process))


def band_lines(w, h, **values):
    return BandLines(BandLinesParams(width=w, height=h, **values), spectrum(512), Constant(0.6))


def spectral(w, h, **values):
    return SpectralVisualizerModule(SpectralVisualizerParams(width=w, height=h, **values), spectrum(512))


def umbra(w, h, **values):
    return UmbraModule(UmbraParams(width=w, height=h, **{"sim_height": 270, **values}))


BUILDERS: dict[str, Callable] = {
    "BlueBackNGrayModule": blue_back,
    "GridSwapModule": grid_swap,
    "NoiseBarsModule": noise_bars,
    "MeshShroudModule": mesh,
    "BandLines": band_lines,
    "SpectralVisualizerModule": spectral,
    "UmbraModule": umbra,
}


def picture(module: BaseAVModule, width: int = 160, height: int = 90, count: int = 16, fps: int = 30) -> np.ndarray:
    """The last of *count* frames, in linear light and unclipped."""
    with HeadlessRenderer(ObliquePatch(tick_callback=lambda t: module), width, height) as renderer:
        for i in range(count):
            frame = renderer.render_frame(i / fps)
        return frame[..., :3].copy()


def test_every_audio_reactive_module_is_covered() -> None:
    names = {name for name, spec in discover_modules().items() if spec.category in ("audio_reactive", "experimental")}
    assert names - {"WaveformModule"} == set(BUILDERS)  # that one is in test_number_blocks.py


@pytest.mark.parametrize("name", BUILDERS)
def test_renders_with_the_uniforms_its_shaders_use(name: str) -> None:
    module = BUILDERS[name](160, 90)
    was_on = gl.debug_mode()
    gl.set_debug_mode(True)
    try:
        with collect_warnings(isolated=True) as warnings, gl.record_draws() as draws:
            frame = picture(module, count=4)
    finally:
        gl.set_debug_mode(was_on)
    assert not [finding.message for finding in _uniform_findings(warnings, draws)]
    assert frame.max() > 0.05


@pytest.mark.parametrize("name", BUILDERS)
def test_every_number_has_a_range_and_a_doc(name: str) -> None:
    module = BUILDERS[name](160, 90)
    while type(module).__name__ != name:
        module = module.params.input_texture
    for number in numeric_fields(type(module.params)):
        assert number.min is not None and number.max is not None and number.doc, number.name
    assert discover_modules()[name].example


# GridSwap and the generators without a case of their own below pass the bar as it is.
# MeshShroud: where its lines cross, light exceeds 1 and clipping depends on the size (see below).
# Umbra: judged through finish(), as it is used.
@pytest.mark.extended
@pytest.mark.parametrize("name", sorted(set(BUILDERS) - {"MeshShroudModule", "UmbraModule"}))
def test_meets_the_module_bar(name: str) -> None:
    assert_module_bar(BUILDERS[name])


@pytest.mark.extended
def test_umbra_meets_the_module_bar_when_finished() -> None:
    assert_module_bar(lambda w, h: umbra(w, h).finish())


def test_mesh_shroud_has_the_same_light_at_any_size() -> None:
    small = picture(mesh(480, 270), 480, 270)
    large = picture(mesh(960, 540), 960, 540)
    large = large.reshape(270, 2, 480, 2, 3).mean(axis=(1, 3))
    result = golden.diff(*(np.round(np.clip(a, 0, 1) * 255).astype(np.uint8) for a in (small, large)))
    assert result.mean_abs <= 3 * golden.MAX_MEAN_ABS and result.pct_over < 3 * golden.MAX_PCT_OVER, result


EFFECTS = [
    (blue_back, "n_circles", 4, 40, {}),
    (blue_back, "mod_depth", 0.0, 1.0, {"audio_level": 1.0}),
    (blue_back, "audio_level", 0.0, 1.0, {"mod_depth": 1.0}),
    (blue_back, "strip_offset", 0.0, 100.0, {}),
    (grid_swap, "grid_size", 0, 8, {}),
    (grid_swap, "swap_frequency", 0.0, 7.0, {}),
    (grid_swap, "swap_phase", 0.0, 3.0, {}),
    (grid_swap, "num_swaps", 1, 64, {}),
    (mesh, "amplitude", 0.0, 2.0, {}),
    (band_lines, "num_bands", 32, 512, {}),
    (band_lines, "fade_rate", 0.0, 0.99, {}),
    (spectral, "num_bands", 32, 512, {}),
    (umbra, "scene", 0.0, 1.0, {}),
    (umbra, "shot", 0.0, 1.0, {"scene": 0.0}),
    (umbra, "intensity", 0.5, 2.0, {}),
    (umbra, "flow", 0.0, 3.0, {}),
    (umbra, "trail", 0.2, 3.0, {}),
    (umbra, "palette", 0.0, 1.0, {}),
    (umbra, "sim_height", 90, 180, {}),
]


@pytest.mark.extended
@pytest.mark.parametrize("build,name,low,high,others", EFFECTS, ids=[f"{e[0].__name__}.{e[1]}" for e in EFFECTS])
def test_every_value_changes_the_picture(build, name, low, high, others) -> None:
    size = (320, 180)
    first, second = (picture(build(*size, **others, **{name: value}), *size) for value in (low, high))
    assert np.abs(first - second).max() > 0.05


def test_band_lines_takes_its_analysers_from_its_params() -> None:
    params = BandLinesParams(
        width=160, height=90, band_levels_processor=spectrum(512), spectral_centroid_processor=Constant(0.6)
    )
    assert np.array_equal(picture(BandLines(params)), picture(band_lines(160, 90)))
    with pytest.raises(ValueError, match="band_levels_processor"):
        BandLines(BandLinesParams(width=160, height=90))


def test_the_examples_build_and_draw() -> None:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    names = {cls.__name__: cls for cls in globals().values() if isinstance(cls, type)}
    names |= {"width": 160, "height": 90, "audio": audio, "source": lines(160, 90)}
    names |= {key: NormalizedAmplitudeOperator(audio) for key in ("kick", "bass", "mid", "hat", "energy")}
    assert {FFTBands, SpectralCentroid, AudioFeatures} <= set(names.values())
    for name in BUILDERS:
        scope = dict(names)
        exec(discover_modules()[name].example, scope)
        module = [value for key, value in scope.items() if key not in names and key != "__builtins__"]
        assert len(module) == 1, name
        picture(module[0], count=2)


@pytest.mark.parametrize("name", BUILDERS)
def test_golden(name: str) -> None:
    actual = frames(BUILDERS[name], golden.WIDTH, golden.HEIGHT)[-1]
    path = golden.GOLDEN_ROOT / golden.current_platform() / f"module_{name}.png"
    if os.environ.get("OBLIQUE_UPDATE_GOLDEN"):
        Image.fromarray(actual).save(path, optimize=True)
    assert path.is_file(), f"Create it with: OBLIQUE_UPDATE_GOLDEN=1 pytest {__file__}"
    result = golden.diff(golden.load_frame(path), actual)
    assert result.matches, f"{name}: {result}"
