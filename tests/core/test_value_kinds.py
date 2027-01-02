"""A value of the wrong kind is refused while the patch is built, whatever scene it is in."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from oblique.core.errors import ObliqueError
from oblique.core.patch_loader import load_patch
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.bits import BitsModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.ratio import RatioModule

PATCH = """
from oblique import ObliquePatch
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.bits import BitsModule


def oblique_patch(width, height):
    noise = VisualNoiseModule(VisualNoiseParams(width=width, height=height))
    hidden = noise.to(BitsModule, name="bits", depth="deep")
    return ObliquePatch(scenes={"shown": noise, "hidden": hidden})
"""


def noise() -> VisualNoiseModule:
    return VisualNoiseModule(VisualNoiseParams(width=64, height=36))


def test_a_mistake_in_a_hidden_scene_is_found_on_load_with_its_line(tmp_path: Path) -> None:
    file = tmp_path / "wrong.py"
    file.write_text(PATCH)

    with pytest.raises(ObliqueError) as caught:
        load_patch(str(file), 64, 36)

    error = caught.value
    assert error.code == "PATCH_VALUE_KIND"
    assert error.message == "bits: depth takes a number or a function, not 'deep'."
    assert (error.file, error.line) == (str(file), 9)


@pytest.mark.parametrize("value", ["1", (1, 2), None, [0.5]])
def test_a_number_field_refuses_other_kinds(value: object) -> None:
    with pytest.raises(ObliqueError, match="brightness takes a number"):
        noise().to(LevelModule, brightness=value)


@pytest.mark.parametrize("value", [1, 0.5, True, np.float32(0.5), np.int64(2), lambda: 0.5])
def test_a_number_field_takes_all_numbers_and_functions(value: object) -> None:
    noise().to(LevelModule, brightness=value)


def test_pairs_modules_and_options_are_checked_too() -> None:
    with pytest.raises(ObliqueError, match="cell takes 2 values"):
        noise().to(RatioModule, cell=5)
    with pytest.raises(ObliqueError, match="not VisualNoiseModule"):
        noise().to(BitsModule, depth=noise())
    with pytest.raises(ObliqueError, match="takes CompositeOp, such as"):
        noise().mix(noise(), op="light")
    noise().to(RatioModule, cell=(5, 5)).mix(noise(), op=CompositeOp.LIGHT)
