"""Loom: a slow field woven in bits. The bits are the thread and the field, coloured, is the dye."""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.bits import BitsModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.field import FieldModule, FieldParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    pattern = FieldModule(FieldParams(**size, name="pattern", warp=0.6, speed=0.1, scale=1.6, detail=2.0, level=0.65))
    thread = pattern.to(
        BitsModule, name="thread", depth=4, strips=15, column=6, taper=1.0, gap=2, gain=lambda: 1.1 + 0.6 * f.bass
    )
    dye = FieldModule(
        FieldParams(**size, name="dye", warp=0.8, speed=0.06, scale=1.2, level=0.8, detail=2.0, intensity=0.35)
    )
    dyed = dye.to(PaletteModule, palette=["#0d3b4f", "#1fa38a", "#f2b134", "#ed553b"], contrast=1.4).finish(
        exposure=lambda: 1.0 + 0.8 * f.kick, vignette=0.3
    )
    out = dyed.to(MatteModule, name="weave", matte_texture=thread, feather=0.0)  # after the finish, so it stays hard
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
