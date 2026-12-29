"""SymmetryModule."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from oblique import BaseAVModule
from oblique.modules.effects.symmetry import MODES, SymmetryModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from tests.conftest import create_gpu_context
from tests.module_bar import SIZE, assert_module_bar, frames, lines
from tests.modules.test_finish import Field, render


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


def figure(width: int, height: int, **values) -> BaseAVModule:
    """Something with no symmetry of its own."""
    values = {"shape": "line", "count": 3, "spread": 0.13, "rotation": 27.0, "thickness_px": 6.0, **values}
    return ShapesModule(ShapesParams(width=width, height=height, **values))


def folded(width: int = 480, height: int = 270, **values) -> np.ndarray:
    return render(figure(width, height).to(SymmetryModule, **values), width, height)[..., 0]


@pytest.mark.parametrize("mode", [m for m in MODES if m != "kaleido"])
def test_mirrors_meet_the_module_bar(mode) -> None:
    assert_module_bar(lambda width, height: lines(width, height).to(SymmetryModule, mode=mode))


def test_kaleido_is_about_the_same_at_any_size() -> None:
    # A turned picture is resampled, which softens a hard edge by about a pixel at either size. That
    # is within the mean tolerance of the module bar but not within its share of differing pixels.
    def ring(width: int, height: int) -> BaseAVModule:
        return figure(width, height, shape="ring").to(SymmetryModule)

    small = frames(ring, *SIZE, count=1)[0].astype(float)
    large = Image.fromarray(frames(ring, 2 * SIZE[0], 2 * SIZE[1], count=1)[0])
    difference = np.abs(small - np.asarray(large.resize(SIZE, Image.Resampling.BOX)))
    assert difference.mean() <= 4.5
    assert (difference.max(axis=2) > 12).mean() < 0.08


@pytest.mark.parametrize("width", [480, 481])
@pytest.mark.parametrize("rotation", [0.0, 33.0])
def test_mirror_x_equals_its_own_flip(width, rotation) -> None:
    picture = folded(width, mode="mirror_x", rotation=rotation)
    assert picture.max() > 0.5
    assert np.array_equal(picture, picture[:, ::-1])


def test_mirrors_keep_one_side() -> None:
    source = render(figure(480, 270), 480, 270)[..., 0]  # row 0 is the top
    assert folded(mode="mirror_x")[:, :240] == pytest.approx(source[:, :240], abs=1e-3)
    top = folded(mode="mirror_y")
    assert top[:135] == pytest.approx(source[:135], abs=1e-3)
    assert np.array_equal(top, top[::-1])
    quad = folded(mode="quad")
    assert quad[:135, :240] == pytest.approx(source[:135, :240], abs=1e-3)
    assert np.array_equal(quad, quad[::-1]) and np.array_equal(quad, quad[:, ::-1])


def test_center_moves_the_mirror() -> None:
    picture = folded(mode="mirror_x", center=(0.25, 0.5))
    assert picture[:, :240] == pytest.approx(picture[:, :240][:, ::-1], abs=1e-3)


@pytest.mark.parametrize("segments", [3, 6])
def test_kaleido_repeats_around_and_keeps_circles_round(segments) -> None:
    picture = folded(segments=segments, rotation=10.0)
    square = Image.fromarray(picture[:, 105:375])
    turned = np.asarray(square.rotate(360.0 / segments, resample=Image.Resampling.BICUBIC))
    y, x = np.mgrid[0:270, 0:270]
    inside = np.hypot(x - 134.5, y - 134.5) < 130
    assert np.abs(turned - np.asarray(square))[inside].mean() < 0.01
    assert picture[:, 105:375][inside].max() > 0.5

    # Further out than half the frame height the picture behind the mirrors repeats, so compare inside.
    ring = figure(480, 270, shape="ring")
    difference = np.abs(render(ring.to(SymmetryModule, segments=segments), 480, 270) - render(ring, 480, 270))
    assert difference[:, 105:375][inside].max() < 0.35


@pytest.mark.parametrize("mode", MODES)
def test_no_edges_appear_inside_the_frame(mode) -> None:
    flat = Field(320, 180, 0.5).to(SymmetryModule, mode=mode, center=(0.2, 0.8), rotation=41.0)
    assert render(flat, 320, 180)[..., :3] == pytest.approx(0.5, abs=1e-3)


def test_unknown_mode() -> None:
    with pytest.raises(ValueError, match="mirror_x, mirror_y, quad, kaleido"):
        lines(8, 8).to(SymmetryModule, mode="diagonal")
