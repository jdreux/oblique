"""Chart: a sea floor with its soundings, as on a nautical chart.

The sound is the daylight, and each kick sounds the highest place in view.
"""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.figures import FiguresModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.readout import ReadoutModule
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.generative.field import FieldModule, FieldParams

CELL = (60, 40)


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    floor = FieldModule(
        FieldParams(
            width=width, height=height, name="floor", warp=0.5, speed=0.08, scale=1.6, detail=4.0, intensity=1.6
        )
    )
    water = floor.to(
        ReliefModule, name="lamp", lamp=(-0.8, 0.6), lamp_height=0.35, reach=lambda: 0.9 + 0.8 * f.energy, gloss=0.3
    ).to(PaletteModule, palette=["#06283d", "#1d6f86", "#8fd0c4", "#f6f1dc"], contrast=1.3)
    soundings = floor.to(FiguresModule, cell=CELL, reverse=1.01, depth=0.3)
    chart = water.finish(exposure=0.9).mix(soundings, amount=0.6, op=CompositeOp.SCREEN)
    out = chart.to(
        ReadoutModule,
        values_texture=floor,
        find="bright",
        cell=CELL,
        hits=lambda: f.kick_count,
        size=8,
        place=(0.7, -0.4),
        line=2,
        color="#ff8a5c",
    )
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
