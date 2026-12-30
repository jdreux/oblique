"""Finish: one source, cut down the middle. Left as the module draws it, right with bloom and grade."""

from pathlib import Path

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.media_module import MediaModule, MediaParams
from oblique.modules.effects.bloom import BloomModule
from oblique.modules.effects.grade import GradeModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    # A wireframe surface that turns slowly, lobes of it changing when the drums come in
    knot = CalabiYau(
        CalabiYauParams(
            **size,
            scale=lambda: 0.56 + 0.05 * f.kick,
            speed=0.35,
            n_folds=lambda: 5 if f.groove > 0.5 else 3,
            amplitude=lambda: 0.6 * f.kick,
            bass=lambda: f.bass,
        )
    )
    source = knot.to(PaletteModule, palette=["#7a2400", "#ffb13b", "#fff6e0"], contrast=2.0)

    # An opaque black and white picture as the mask. Black must be opaque: where the top of a blend
    # is transparent, the bottom shows through.
    mask = str(Path(__file__).with_name("right_half.png"))
    right = MediaModule(MediaParams(**size, file_path=mask, aspect_mode="stretch"))
    left = right.to(LevelModule, invert=True)

    finished = source.to(BloomModule, intensity=1.1, threshold=0.25).to(
        GradeModule, exposure=lambda: 0.1 + 0.35 * f.kick, fringe=0.4
    )
    plain = left.mix(source, amount=1.0, op=CompositeOp.MULTIPLY)
    finished = right.mix(finished, amount=1.0, op=CompositeOp.MULTIPLY)
    out = finished.mix(plain, amount=1.0, op=CompositeOp.ADD)

    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
