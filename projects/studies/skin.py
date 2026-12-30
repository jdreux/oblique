"""Skin: Morphogen's growth, its light from the side, and Sounding's fronts that show only what they pass."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, Ease, ObliquePatch, Score
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.fronts import FrontsModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.generative.growth import GrowthModule, GrowthParams
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    score = Score(f)
    size = dict(width=width, height=height)
    swing = Ease(-0.9, 4.0)

    seed = ShapesModule(ShapesParams(**size, name="seed", count=1, radius=0.2, center=(-0.35, -0.05)))
    tissue = GrowthModule(
        GrowthParams(**size, name="tissue", seed_texture=seed, rule=lambda: "dividing" if score.drums else "folds")
    )
    lit = tissue.to(
        ReliefModule,
        name="lamp",
        lamp=(lambda: swing.to(-0.9 if score.drums else 0.5), 0.45),
        lamp_height=0.25,
        reach=0.8,
        gloss=0.6,
        ground=0.12,
    )
    bone = lit.to(PaletteModule, name="bone", palette=["#1c1712", "#b7ab97", "#fff8ec"])
    waves = tissue.to(
        FrontsModule, name="waves", ages=lambda: score.kicks, center=(-0.35, -0.05), tail=0.1, intensity=1.2
    ).to(PaletteModule, name="cold", palette=["#003d30", "#0ad9a0", "#c8fff0"])
    out = waves.mix(bone, amount=1.0, op=CompositeOp.LIGHT).finish(exposure=0.6)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
