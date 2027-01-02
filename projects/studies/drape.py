"""Drape: the sound hung up as cloth. Its samples are the folds, and a slow displacement gives them weight."""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.waveform import WaveformModule, WaveformParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.relief import ReliefModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    folds = WaveformModule(WaveformParams(width=width, height=height, name="folds", audio_input=audio, gain=0.9))
    hung = folds.to(BlurModule, name="soft", blur_amount=24.0).to(
        DisplaceModule, name="weight", amount=0.12, scale=1.4, speed=0.15
    )
    cloth = hung.to(
        ReliefModule,
        name="lamp",
        lamp=(-0.6, 0.5),
        lamp_height=0.4,
        reach=lambda: 0.8 + 0.6 * f.energy,
        depth=0.1,
        round_px=20.0,
        gloss=0.7,
    )
    colour = cloth.to(PaletteModule, palette=["#0b0a2a", "#3b2a8c", "#c45a9c", "#ffe3ea"], contrast=1.2)
    out = colour.finish(exposure=0.8, vignette=0.4)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
