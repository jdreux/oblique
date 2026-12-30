"""DisplaceModule."""

import numpy as np
import pytest

from oblique.modules.effects.displace import MODES, DisplaceModule
from tests.module_bar import assert_module_bar, lines
from tests.modules.motion_helpers import Disc, centroid, render


def _build(mode: str, **values):
    def build(width, height):
        if mode == "map":
            values.setdefault("map_texture", Disc(width, height, color=(1.0, 0.0, 0.0), radius=0.3))
        return lines(width, height).to(DisplaceModule, mode=mode, **values)

    return build


@pytest.mark.parametrize("mode", MODES)
def test_module_bar(gpu, mode: str) -> None:
    assert_module_bar(_build(mode))


@pytest.mark.parametrize("mode", MODES)
def test_amount_0_is_the_input(gpu, mode: str) -> None:
    (source,) = render(lines, 160, 90, [0.2])
    (warped,) = render(_build(mode, amount=0.0), 160, 90, [0.2])
    assert np.abs(warped - source)[..., :3].max() < 0.02


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_shifts_the_picture(gpu, mode: str) -> None:
    (source,) = render(lines, 160, 90, [0.2])
    (warped,) = render(_build(mode, amount=0.08), 160, 90, [0.2])
    assert np.abs(warped - source)[..., :3].mean() > 0.01


def test_map_red_1_shifts_right_by_amount_of_the_height(gpu) -> None:
    def build(width, height):
        dot = Disc(width, height)
        everywhere = Disc(width, height, color=(1.0, 0.0, 0.0), radius=-1.0)
        return dot.to(DisplaceModule, mode="map", map_texture=everywhere, amount=0.2)

    (frame,) = render(build, 320, 180, [0.0])
    # Reading 0.2 further right moves the picture left
    assert centroid(frame) == pytest.approx((-0.2, 0.0), abs=0.005)


@pytest.mark.parametrize("mode", MODES)
def test_edges_are_mirrored_not_blank_or_smeared(gpu, mode: str) -> None:
    def build(width, height):
        flat = Disc(width, height, radius=-1.0)
        maps = {"map_texture": Disc(width, height, color=(1.0, 1.0, 0.0), radius=-1.0)} if mode == "map" else {}
        return flat.to(DisplaceModule, mode=mode, amount=0.4, **maps)

    (frame,) = render(build, 160, 90, [0.3])
    # Mirrored reads may round to the next half-float below 1
    assert np.abs(frame[..., :3] - 1.0).max() <= 2**-11


def test_bad_modes_are_refused_when_built() -> None:
    with pytest.raises(ValueError, match="Unknown mode"):
        _build("twist")(64, 36)
    with pytest.raises(ValueError, match="map_texture"):
        lines(64, 36).to(DisplaceModule, mode="map")
