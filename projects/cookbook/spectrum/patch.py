"""Spectrum as terrain: thin horizontal rules, lifted into ridges by the spectrum beneath them."""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.symmetry import SymmetryModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule
from oblique.processing.fft_bands import FFTBands


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    # The spectrum is not shown: it is the height map. Green moves the picture up or down, red sideways.
    bars = SpectralVisualizerModule(SpectralVisualizerParams(width=width, height=height), FFTBands(audio, num_bands=96))
    heights = bars.to(BlurModule, blur_amount=34.0).to(PaletteModule, palette=["#00ff00", "#00ff00"])
    heights = heights.to(TransformModule, scale=(0.7, 1.2), pivot=(0.5, 0.0), translate=(-0.5, 0.0), outside="smear")
    # One segment of a kaleidoscope is a mirror: the low notes stand in the middle, the high ones fall away
    heights = heights.to(SymmetryModule, segments=1)

    rules = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="rules",
            shape="line",
            radius=1.0,
            count=lambda: 28 if f.groove > 0.5 else 12,
            spread=lambda: 0.023 if f.groove > 0.5 else 0.052,
            thickness_px=lambda: 1.4 + 1.2 * f.kick,
            glow=0.2,
            intensity=lambda: 0.8 + 0.5 * f.kick,
        )
    )
    land = rules.to(DisplaceModule, name="land", mode="map", map_texture=heights, amount=lambda: -0.2 - 0.14 * f.kick)
    # Seen from slightly off level, set low in the frame
    set_low = land.to(TransformModule, angle=-4.0, translate=(0.0, 0.12))
    colour = set_low.to(PaletteModule, palette=["#0b2a52", "#57b8d8", "#f4fbff"], contrast=1.3)
    out = colour.finish(exposure=0.2)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
