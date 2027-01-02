"""BloomModule, GradeModule and finish()."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.param_store import ParamStore
from oblique.core.registry import discover_modules
from oblique.modules.effects.bloom import BloomModule
from oblique.modules.effects.grade import GradeModule
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar, lines


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


class Field(BaseAVModule):
    """A linear value that is ``level``, or a ramp from 0 to ``level`` across the frame."""

    frag_shader_path = str(Path(__file__).with_name("field.frag"))

    def __init__(self, width: int, height: int, level: float, ramp: bool = False) -> None:
        super().__init__(BaseAVParams(width=width, height=height))
        self.level, self.ramp = level, ramp

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_level": self.level, "u_ramp": int(self.ramp)}


def render(module: BaseAVModule, width: int, height: int, t: float = 0.0) -> np.ndarray:
    patch = ObliquePatch(tick_callback=lambda t: module)
    with HeadlessRenderer(patch, width, height, warmup=0.0) as renderer:
        return renderer.render_frame(t)[..., :3].copy()


def test_bloom_meets_the_module_bar() -> None:
    assert_module_bar(lambda width, height: lines(width, height).to(BloomModule))


def test_grade_meets_the_module_bar() -> None:
    # After bloom, as it is used. Tone mapping is per pixel, so bare HDR hairlines differ more by size.
    assert_module_bar(lambda width, height: lines(width, height).finish())


def test_grade_maps_mid_grey_to_srgb() -> None:
    picture = render(Field(64, 36, 0.18).to(GradeModule, tonemap="none", exposure=0.0), 64, 36)
    assert picture[12:24, 20:44].mean() == pytest.approx(0.46, abs=0.01)


@pytest.mark.parametrize("tonemap", ["none", "aces", "reinhard"])
def test_dither_leaves_no_bands_in_a_dark_gradient(tonemap) -> None:
    def longest_run(**values) -> int:
        module = Field(1920, 8, 0.1, ramp=True).to(GradeModule, tonemap=tonemap, grain=0.0, vignette=0.0, **values)
        rows = np.round(np.clip(render(module, 1920, 8)[..., 1], 0.0, 1.0) * 255)
        edges = [np.flatnonzero(np.diff(row)) for row in rows]
        return max(int(np.diff(np.concatenate(([-1], row, [1919]))).max()) for row in edges)

    assert longest_run() <= 16
    assert longest_run(dither=False) > 16  # the gradient does band without it


def test_grade_keeps_black_black_and_repeats_its_noise() -> None:
    black = render(Field(160, 90, 0.0).finish(grain=2.0), 160, 90)
    assert black.max() == 0.0

    grey = Field(160, 90, 0.18).to(GradeModule, grain=1.0)
    first, again, later = (render(grey, 160, 90, t) for t in (1.0, 1.0, 1.5))
    assert np.array_equal(first, again)
    assert not np.array_equal(first, later)


def test_grade_values() -> None:
    def centre(level: float, **values) -> float:
        module = Field(64, 36, level).to(GradeModule, tonemap="none", grain=0.0, dither=False, **values)
        return float(render(module, 64, 36)[18, 32, 1])

    assert centre(0.09, exposure=1.0) == pytest.approx(centre(0.18), abs=0.002)
    assert centre(0.18, contrast=2.0) == pytest.approx(centre(0.18), abs=0.002)  # the pivot
    assert centre(0.4, contrast=2.0) > centre(0.4) and centre(0.05, contrast=2.0) < centre(0.05)
    with pytest.raises(ValueError, match="tonemap"):
        Field(8, 8, 0.0).to(GradeModule, tonemap="filmic")


def test_bloom_passes_light_above_the_threshold_and_adds_no_haze() -> None:
    def rendered(**values) -> np.ndarray:
        return render(lines(960, 540).to(BloomModule, **values), 960, 540)

    source = render(lines(960, 540), 960, 540)
    glow = rendered() - source
    assert glow.min() >= -1e-3 and glow.max() > 0.2
    dim = render(Field(960, 540, 0.5).to(BloomModule, threshold=2.0), 960, 540)
    assert dim == pytest.approx(0.5, abs=1e-3)
    assert rendered(intensity=0.0) == pytest.approx(source, abs=5e-3)
    # Corners, far from every line: exactly as black as before
    assert rendered()[:30, :30].max() < 0.002
    # The glow holds no more light than the source has
    assert glow.sum() <= 0.6 * source.sum()


def test_bloom_radius_and_levels_widen_the_glow() -> None:
    def far_light(**values) -> float:
        module = lines(480, 270).to(BloomModule, **values)
        return float(render(module, 480, 270)[130:145, 250:265].mean())  # inside the ring

    assert far_light(radius=1.0) > far_light(radius=0.0)
    assert far_light(levels=6) > far_light(levels=1)


def test_finish_is_bloom_then_grade_with_stable_keys() -> None:
    store = ParamStore()
    with store.rebuild():
        finished = lines(64, 36).finish(exposure=1.0)
    assert isinstance(finished, GradeModule) and isinstance(finished.params.input_texture, BloomModule)
    assert finished.value("exposure") == 1.0
    assert (finished.name, finished.params.input_texture.name) == ("grade", "bloom")
    keys = {entry.key for entries in finished.param_entries.values() for entry in entries}
    assert {"grade.exposure", "grade.vignette"} <= keys


def test_output_tags() -> None:
    specs = discover_modules()
    tags = {name: specs[name].output for name in ("BloomModule", "GradeModule", "BloomGradeModule", "UmbraModule")}
    assert tags == {
        "BloomModule": "linear",
        "GradeModule": "display",
        "BloomGradeModule": "display",
        "UmbraModule": "linear",
    }
    assert specs["LevelModule"].output == "linear"
    assert specs["PolkaDotsModule"].output == "display"
