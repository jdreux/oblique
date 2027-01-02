"""Strata: the spectrum over time as ground, each row a layer, lit from the side by one low lamp.

The same history can be read as figures or printed. Here it is only height.
"""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.generative.history import HistoryModule, HistoryParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio, num_bands=48)

    layers = HistoryModule(
        HistoryParams(width=width, height=height, name="layers", levels=lambda: f.spectrum, cell=(40, 36), rate=6.0)
    )
    ground = layers.to(BlurModule, name="wear", blur_amount=16.0).to(
        ReliefModule, name="lamp", lamp=(1.1, 0.5), lamp_height=0.25, reach=1.0, depth=0.22, round_px=4.0, gloss=0.3
    )
    colour = ground.to(PaletteModule, palette=["#1a0f14", "#8a3b1e", "#e59a4f", "#ffe9c4"], contrast=1.2)
    out = colour.finish(exposure=0.8, vignette=0.4)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
