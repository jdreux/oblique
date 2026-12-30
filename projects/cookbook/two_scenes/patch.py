"""Two scenes: rings that interfere while the drums rest, a band of rules that cuts in with them."""

import math

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    now = [0.0]
    size = dict(width=width, height=height)

    def rings(name, spread):
        return ShapesModule(
            ShapesParams(
                **size, name=name, count=50, radius=0.66, spread=spread, thickness_px=5.5, glow=0.0, intensity=0.75
            )
        )

    # Calm: two sets of rings with centres a little apart. Where they cross, slow moire bands travel.
    # DIFFERENCE, not MULTIPLY: a blend shows the bottom picture wherever the top one is transparent.
    drifted = rings("far", 0.0133).to(
        TransformModule, scale=(0.7, 0.7), pivot=(0.9, 0.3), translate=(lambda: 0.022 * math.sin(now[0] / 5), 0.012)
    )
    near = rings("near", 0.0128).to(TransformModule, scale=(0.7, 0.7), pivot=(0.9, 0.3))
    calm = near.mix(drifted, amount=1.0, op=CompositeOp.DIFFERENCE).finish(exposure=-0.9)

    def rules(name, spread):
        return ShapesModule(
            ShapesParams(
                **size,
                name=name,
                shape="line",
                count=64,
                spread=spread,
                rotation=lambda: 90.0 - 14.0 * math.cos(now[0] / 9),
                radius=lambda: 0.17 + 0.13 * f.kick,
                thickness_px=8.0,
                glow=0.0,
            )
        )

    # Drums: one band of upright rules over a second set spaced a little wider. The moire stripes run
    # along the band and drift as the spacing breathes, and a kick makes the whole band jump taller.
    breathing = rules("wide", lambda: 0.0283 + 0.0012 * math.sin(now[0] / 2.5))
    hard = rules("close", 0.0256).mix(breathing, amount=1.0, op=CompositeOp.DIFFERENCE).finish(exposure=-0.9)

    def tick(t: float):
        now[0] = t
        return hard if f.groove > 0.5 else calm

    return ObliquePatch(audio_output=audio, tick_callback=tick)
