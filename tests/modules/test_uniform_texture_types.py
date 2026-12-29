import sys
from pathlib import Path

import pytest

from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.usefixtures("stubbed_deps")


def test_texture_uniforms_use_moderngl_texture_type():
    texture_type = sys.modules["moderngl"].Texture

    composite = load_module(
        "oblique.modules.composition.composite_module",
        ROOT / "oblique/modules/composition/composite_module.py",
    )
    feedback = load_module(
        "oblique.modules.effects.feedback",
        ROOT / "oblique/modules/effects/feedback.py",
    )
    transform = load_module(
        "oblique.modules.utility.transform",
        ROOT / "oblique/modules/utility/transform.py",
    )
    blur = load_module(
        "oblique.modules.effects.blur_module",
        ROOT / "oblique/modules/effects/blur_module.py",
    )
    level = load_module(
        "oblique.modules.effects.level_module",
        ROOT / "oblique/modules/effects/level_module.py",
    )
    barrel = load_module(
        "oblique.modules.effects.barrel_distortion",
        ROOT / "oblique/modules/effects/barrel_distortion.py",
    )
    grid_swap = load_module(
        "oblique.modules.audio_reactive.grid_swap_module",
        ROOT / "oblique/modules/audio_reactive/grid_swap_module.py",
    )
    pauric = load_module(
        "oblique.modules.audio_reactive.pauric_squares_module",
        ROOT / "oblique/modules/audio_reactive/pauric_squares_module.py",
    )
    media = load_module(
        "oblique.modules.core.media_module",
        ROOT / "oblique/modules/core/media_module.py",
    )

    assert composite.CompositeUniforms.__annotations__["u_top_tex"] is texture_type
    assert composite.CompositeUniforms.__annotations__["u_bottom_tex"] is texture_type
    assert feedback.FeedbackUniforms.__annotations__["u_input_texture"] is texture_type
    assert transform.TransformUniforms.__annotations__["u_texture"] is texture_type
    assert blur.BlurUniforms.__annotations__["u_input_texture"] is texture_type
    assert level.LevelUniforms.__annotations__["u_texture"] is texture_type
    assert barrel.BarrelDistortionUniforms.__annotations__["u_texture"] is texture_type
    assert grid_swap.GridSwapModuleUniforms.__annotations__["u_tex0"] is texture_type
    assert pauric.PauricSquaresUniforms.__annotations__["u_texture"] is texture_type
    assert media.MediaUniforms.__annotations__["u_tex"] is texture_type
