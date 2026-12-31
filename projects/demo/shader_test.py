from math import sin

from oblique.core.oblique_patch import ObliquePatch
from oblique.modules.audio_reactive.blue_back_n_gray import BlueBackNGrayModule, BlueBackNGrayParams
from oblique.modules.audio_reactive.ikeda_test_pattern import IkedaTestPatternModule, IkedaTestPatternParams
from oblique.modules.core.base_av_module import BaseAVModule
from oblique.modules.effects.barrel_distortion import BarrelDistortionModule
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.utility.debug import DebugModule, DebugParams


def oblique_patch(width: int, height: int) -> ObliquePatch:

    DebugModule(DebugParams(width=width, height=height))

    ikeda_test_pattern_module = IkedaTestPatternModule(IkedaTestPatternParams(width=width, height=height))

    # --- Effect chains using .to() ---

    ikeda_test_pattern_module.to(BarrelDistortionModule).to(BlurModule, blur_amount=1000000.0, kernel_size=5)

    blue_back_n_gray_module = BlueBackNGrayModule(
        BlueBackNGrayParams(
            width=width,
            height=height,
            strip_offset=50.0,
            n_circles=64,
        )
    )

    def tick_callback(t: float) -> BaseAVModule:
        blue_back_n_gray_module.params.strip_offset = 50.0 * (sin(t) - 0.5)
        return blue_back_n_gray_module

    return ObliquePatch(tick_callback=tick_callback)
