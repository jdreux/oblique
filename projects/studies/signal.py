"""Signal: the torn face of brief 04, which took five slab and warp chains and a page of camera arithmetic."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, Ease, ObliquePatch, Score
from oblique.core.paths import package_root
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.framing import FramingModule
from oblique.modules.core.media_module import MediaModule, MediaParams
from oblique.modules.effects.tear import TearModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

HEAD = package_root().parent / "projects/studies/head.png"
EYES = (0.09, 0.115)  # in head.png, right and up from the middle, in frame heights


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    score = Score(f)
    size = dict(width=width, height=height)
    near, across = Ease(0.9, 1.5), Ease(0.0, 1.5)

    face = MediaModule(MediaParams(**size, name="face", file_path=str(HEAD)))
    framed = face.to(
        FramingModule,
        name="camera",
        look_at=EYES,
        place=(lambda: across.to(-0.45 if score.drums else 0.1), 0.1),
        zoom=lambda: near.to(2.4 if score.drums and score.drop > 1 else 1.5 if score.drums else 0.9),
    )
    lines = ShapesModule(
        ShapesParams(
            **size, name="lines", shape="line", count=60, radius=1.2, spread=1 / 58, thickness_px=9.5, glow=0.0
        )
    )
    raster = framed.mix(lines, amount=1.0, op=CompositeOp.MULTIPLY)
    torn = raster.to(
        TearModule,
        amount=lambda: 0.35 * f.kick,
        pattern=lambda: f.kick_count,
        bands=11.0,
        share=0.5,
        split=0.014,
    )
    fine = torn.to(
        TearModule, name="fine", amount=lambda: 0.05 * f.hat, pattern=lambda: f.hat_count, bands=40.0, length=0.4
    )
    out = fine.finish(exposure=0.1, grain=0.5)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
