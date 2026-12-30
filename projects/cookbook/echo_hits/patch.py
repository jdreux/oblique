"""Echo on hats: every hat throws a blade of light, and its echoes fan out behind it."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.echo import EchoModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    # Two parallel lines that jump to a new angle on each hat: what is left of them draws a circle
    blade = ShapesModule(
        ShapesParams(
            **size,
            name="blade",
            shape="line",
            count=2,
            spread=0.42,
            radius=0.5,
            rotation=lambda: (47.0 * f.hat_count) % 180,
            thickness_px=lambda: 1.0 + 4.0 * f.hat,
            intensity=lambda: 0.4 + 3.0 * f.hat,
        )
    )
    fan = blade.to(
        EchoModule,
        name="fan",
        taps=8,
        interval=lambda: 0.13 if f.groove > 0.5 else 0.3,
        decay=0.84,
        zoom=lambda: 1.04 if f.groove > 0.5 else 0.86,
        rotate=lambda: 3.0 if f.groove > 0.5 else 14.0,
        sim_scale=0.6,
    )
    # The still point the lines turn about
    hub = ShapesModule(
        ShapesParams(
            **size,
            name="hub",
            count=2,
            radius=0.04,
            spread=0.012,
            thickness_px=2.0,
            intensity=lambda: 0.3 + 2.0 * f.kick,
        )
    )
    whole = fan.mix(hub, amount=1.0, op=CompositeOp.ADD)
    colour = whole.to(PaletteModule, palette=["#3d0700", "#ff4a12", "#fff0dc"], contrast=1.5)
    out = colour.to(TransformModule, scale=(0.82, 0.82), pivot=(0.1, 0.5)).finish(exposure=0.3)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
