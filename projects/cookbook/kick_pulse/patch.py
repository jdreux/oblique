"""Kick pulse: a stack of twisted polygons that winds up on every kick and relaxes."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    t = [0.0]

    def beat() -> bool:  # are the drums in?
        return f.groove > 0.5

    stack = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="stack",
            shape="polygon",
            sides=lambda: 6 if beat() else 3,
            count=lambda: 26 if beat() else 9,
            radius=lambda: 0.66 + 0.05 * f.kick if beat() else 0.62,
            spread=lambda: 0.024 if beat() else 0.05,
            # Degrees each polygon turns past the one outside it: a slow drift, wound tighter by a kick
            rotation=lambda: 3.0 + abs(1.2 * t[0] % 16 - 8) + 9.0 * f.kick,
            thickness_px=lambda: 1.4 + 0.9 * f.kick,
            intensity=lambda: 0.75 + 0.3 * f.kick,
            glow=0.15,
        )
    )
    core = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="core",
            shape="polygon",
            count=1,
            radius=0.07,
            thickness_px=5.0,
            glow=0.8,
            intensity=lambda: 0.2 + 5.0 * f.kick,
            rotation=lambda: 20 * t[0],
        )
    )
    # Magnified about a point off centre, so the stack is larger than the frame and sits to the left
    framed = stack.mix(core, amount=1.0, op=CompositeOp.ADD).to(TransformModule, scale=(0.72, 0.72), pivot=(0.9, 0.55))
    out = framed.finish(fringe=0.3)

    def tick(now: float):
        t[0] = now
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
