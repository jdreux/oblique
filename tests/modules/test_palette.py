"""PaletteModule."""

from __future__ import annotations

import numpy as np
import pytest

from oblique.modules.effects.palette import PALETTES, PaletteModule, palette_stops
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar, lines
from tests.modules.test_finish import Field, render

LUMA = np.array([0.2126, 0.7152, 0.0722])


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


def toned(level: float, ramp: bool = False, **values) -> np.ndarray:
    return render(Field(256, 8, level, ramp=ramp).to(PaletteModule, **values), 256, 8)


def test_palette_meets_the_module_bar() -> None:
    assert_module_bar(lambda width, height: lines(width, height).to(PaletteModule))


def test_mono_leaves_a_grey_ramp_unchanged() -> None:
    for top in (1.0, 6.0):
        source = render(Field(256, 8, top, ramp=True), 256, 8)
        assert toned(top, ramp=True, palette="mono") == pytest.approx(source, abs=2e-3 * top)


@pytest.mark.parametrize("name", PALETTES)
def test_every_palette_keeps_black_and_brightness(name) -> None:
    assert toned(0.0, palette=name).max() == 0.0
    for level in (0.02, 0.2, 1.0, 5.0):
        assert toned(level, palette=name)[4, 128] @ LUMA == pytest.approx(level, rel=0.01)


def test_hue_follows_brightness() -> None:
    dark, bright = (toned(level, palette=["#0000ff", "#ff0000"])[4, 128] for level in (0.005, 0.9))
    assert dark[2] > 3 * dark[0] and bright[0] > 2 * bright[2]
    assert toned(0.9, palette=["#000000", (1.0, 0.0, 0.0)])[4, 128, 0] > 1.0  # red at the same brightness
    assert toned(0.3, mix=0.0, palette="ice") == pytest.approx(0.3, abs=1e-3)


@pytest.mark.extended
def test_shift_moves_smoothly_and_never_jumps() -> None:
    steps = np.array([toned(0.2, palette="ember", shift=lambda s=s: s)[4, 128] for s in np.linspace(-2, 2, 161)])
    assert np.abs(np.diff(steps, axis=0)).max() < 0.06
    assert np.ptp(steps, axis=0).max() > 0.2
    assert steps[0] == pytest.approx(steps[-1], abs=1e-3)  # a round trip is 2 long


def test_colour_lists_are_checked() -> None:
    assert len(palette_stops(["#102030", (0.5, 0.5, 0.5)])) == 2
    for bad in ([], ["#ffffff"], ["#ffffff"] * 6, ["#fff", "#000000"], [(255, 0, 0), "#000000"], (1.0, 0.0, 0.0)):
        with pytest.raises(ValueError, match="colour"):
            lines(8, 8).to(PaletteModule, palette=bad)
    with pytest.raises(ValueError, match="ember, ultraviolet, bone, ice, mono"):
        lines(8, 8).to(PaletteModule, palette="sunset")
