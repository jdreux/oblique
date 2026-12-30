"""ShapesModule."""

from __future__ import annotations

import numpy as np
import pytest

from oblique.core.params import numeric_fields
from oblique.modules.generative.shapes import SHAPES, ShapesModule, ShapesParams
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar
from tests.modules.test_finish import render


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


def shapes(width: int = 640, height: int = 360, **values) -> ShapesModule:
    return ShapesModule(ShapesParams(width=width, height=height, **values))


def light(width: int = 640, height: int = 360, **values) -> np.ndarray:
    return render(shapes(width, height, **values), width, height)[..., 0]


def runs(line: np.ndarray) -> int:
    lit = line > 0.3
    return int(np.count_nonzero(lit[1:] & ~lit[:-1]))


@pytest.mark.parametrize("shape", SHAPES)
def test_shapes_meet_the_module_bar(shape) -> None:
    # The default 25 dots are too little light to pass the blank test, so the lattice is larger here.
    count = 12 if shape == "dot" else 5
    assert_module_bar(lambda width, height: shapes(width, height, shape=shape, count=count, rotation=7.0))


def test_a_line_is_as_wide_at_any_size() -> None:
    def width_of_line(height: int) -> float:
        """The line's width as a fraction of the frame height, from the light it puts down."""
        column = light(height * 16 // 9, height, shape="line", count=1, thickness_px=12.0, glow=0.0)[:, height // 2]
        return float(column.sum()) / height

    widths = [width_of_line(height) for height in (270, 540, 1080)]
    assert widths[0] == pytest.approx(12.0 / 900.0, abs=1.0 / 270)
    for width in widths[1:]:
        assert abs(width - widths[0]) * 270 <= 1.0  # in pixels of the smallest frame


def test_a_hairline_keeps_its_light_below_one_pixel() -> None:
    column = light(480, 270, shape="line", count=1, thickness_px=1.0, glow=0.0)[:, 240]
    assert column.sum() == pytest.approx(270 / 900, abs=0.01)


def test_count_and_spread_lay_out_copies() -> None:
    middle_column = 320
    for shape in ("ring", "polygon"):
        assert runs(light(shape=shape, count=4, spread=0.08, glow=0.0)[180:, middle_column]) == 4
    assert runs(light(shape="line", count=7, glow=0.0)[:, middle_column]) == 7
    assert runs(light(shape="grid", count=4, spread=0.1, glow=0.0)[:, middle_column + 15]) == 5  # 4 cells
    dots = light(shape="dot", count=3, spread=0.1, thickness_px=4.0, glow=0.0)
    assert runs(dots[180]) == 3 and runs(dots[:, middle_column]) == 3
    assert light(shape="ring", count=64, radius=0.1, spread=0.06, glow=0.0)[:, :200].max() == 0.0  # none below 0


def test_rotation_turns_lines_and_twists_polygons() -> None:
    assert np.abs(light(shape="line", count=1, rotation=90.0) - light(shape="line", count=1)).max() > 0.3
    assert runs(light(shape="line", count=5, rotation=90.0, glow=0.0)[180]) == 5
    aligned = light(shape="polygon", sides=4)
    assert light(shape="polygon", sides=4, rotation=90.0) == pytest.approx(aligned, abs=0.02)
    assert np.abs(light(shape="polygon", sides=4, rotation=15.0) - aligned).max() > 0.5
    assert light(shape="ring", rotation=33.0) == pytest.approx(light(shape="ring"), abs=1e-3)


def test_glow_is_tight_and_ends_in_black() -> None:
    bare = light(count=1, radius=0.3, glow=0.0)
    glowing = light(count=1, radius=0.3, glow=1.0)
    y, x = np.mgrid[0:360, 0:640]
    distance = np.abs(np.hypot(x - 319.5, y - 179.5) / 360 - 0.3)
    assert glowing[(distance > 0.01) & (distance < 0.03)].min() > 0.0
    assert glowing[distance > 0.11].max() == 0.0
    assert bare[distance > 0.01].max() == 0.0


def test_every_number_accepts_a_function() -> None:
    values = dict(count=3, radius=0.3, spread=0.05, thickness_px=4.0, rotation=20.0, glow=0.5, intensity=2.0, sides=5)
    values |= dict(center=(0.1, 0.05), fill=0.3)
    assert set(values) == {number.name for number in numeric_fields(ShapesParams)}
    called = {name: (lambda v=value: v) for name, value in values.items()}
    assert np.array_equal(light(shape="polygon", **called), light(shape="polygon", **values))
    assert light(shape="polygon", **values).max() == pytest.approx(2.0, abs=0.01)


def test_unknown_shape() -> None:
    with pytest.raises(ValueError, match="ring, line, grid, dot, polygon"):
        shapes(shape="star")
