"""Energy flow: a thin source whose light is drawn into filaments, faster as the music gets louder."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.flow_field import FlowFieldModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    source = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="source",
            # With drums a great ring, without them three long horizontal threads
            shape=lambda: "ring" if f.groove > 0.5 else "line",
            count=lambda: 1 if f.groove > 0.5 else 3,
            radius=lambda: 0.3 + 0.03 * f.kick if f.groove > 0.5 else 0.7,
            spread=0.2,
            thickness_px=lambda: 2.0 + 5.0 * f.kick,
            intensity=lambda: 0.9 + 3.5 * f.kick + 0.6 * f.energy,
        )
    )
    flow = source.to(
        FlowFieldModule,
        name="flow",
        flow=lambda: 0.35 + 2.2 * f.energy * f.energy,
        curl_scale=lambda: 1.3 if f.groove > 0.5 else 0.7,
        decay=1.1,
        inject=14.0,
        sim_scale=0.6,
    )
    # The slow flow alone smears every hit, so each kick also flashes one crisp ring on top, gone in 0.1 s
    hit = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="hit",
            radius=lambda: 0.3 + 0.12 * (1 - f.kick),
            count=1,
            thickness_px=2.0,
            intensity=lambda: 2.2 * f.kick**2,
        )
    )
    colour = flow.mix(hit, amount=1.0, op=CompositeOp.ADD).to(PaletteModule, palette="ember", contrast=1.4)
    # Set off centre and a little closer, so the ring leans out of the frame
    framed = colour.to(TransformModule, scale=(0.76, 0.76), pivot=(0.82, 0.48))
    out = framed.finish(exposure=0.2)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
