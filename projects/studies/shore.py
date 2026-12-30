"""Shore: the black water of Halo, under any picture. Here a ring of light and someone standing before it."""

from oblique import AudioFeatures, AudioFileInput, Ease, ObliquePatch, Score
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.flow_field import FlowFieldModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.water import WaterModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.generative.strokes import StrokesModule, StrokesParams

HORIZON = -0.17
FIGURE = [  # legs and coat, shoulders, head: x0, y0, x1, y1, width in pixels, light
    (0.0, 0.0, 0.0, 0.10, 17.0, 1.0),
    (0.0, 0.07, 0.0, 0.115, 26.0, 1.0),
    (0.0, 0.155, 0.0, 0.16, 15.0, 1.0),
]


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    score = Score(f)
    size = dict(width=width, height=height)
    rise = Ease(-0.2, 3.0)

    ring = ShapesModule(
        ShapesParams(
            **size,
            name="ring",
            count=1,
            radius=lambda: 0.23 + 0.008 * f.kick,
            center=(-0.24, lambda: rise.to(0.12 if score.drums else -0.06)),
            thickness_px=lambda: 3.0 + 5.0 * f.kick,
            intensity=lambda: (3.0 if score.drums else 1.6) + 5.0 * f.kick,
        )
    )
    burning = ring.to(FlowFieldModule, name="fire", flow=0.5, curl_scale=2.2, decay=2.6, inject=30.0)
    someone = StrokesModule(StrokesParams(**size, name="someone", strokes=FIGURE, center=(-0.16, HORIZON)))
    dark = burning.to(MatteModule, name="shape", matte_texture=someone, invert=True)
    shore = dark.to(
        WaterModule,
        name="water",
        horizon=HORIZON,
        drops=lambda: score.kicks,
        drop_at=(-0.6, 4.0),
        swell=lambda: 0.5 + 0.6 * f.energy,
    )
    colour = shore.to(PaletteModule, palette="ember", contrast=1.3)
    out = colour.finish(exposure=0.4, vignette=0.4)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
