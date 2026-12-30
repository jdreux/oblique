"""Palette shift: a horizon of light whose colour says which part of the music this is."""

from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch
from oblique.core.frame import current_frame
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule

# One colour world per section: intro, drop, break, second drop
WORLDS = [
    ["#06224a", "#2f7fd0", "#e6f4ff"],  # cold blue
    ["#4a1200", "#ff7a14", "#fff1d8"],  # amber
    ["#1a0d55", "#7a5cff", "#efeaff"],  # violet
    ["#33261a", "#c9b28a", "#fffaf0"],  # bone
]


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    limb = ShapesModule(
        ShapesParams(
            **size,
            name="limb",
            count=1,
            radius=0.26,
            glow=1.0,
            thickness_px=lambda: 4.0 + 9.0 * f.kick,
            intensity=lambda: 2.0 + 4.0 * f.kick,
        )
    )
    # Thin shells above the limb: many and close when the drums play, few and wide when they rest
    air = ShapesModule(
        ShapesParams(
            **size,
            name="air",
            count=lambda: 12 if f.groove > 0.5 else 5,
            radius=0.43,
            spread=lambda: 0.014 if f.groove > 0.5 else 0.035,
            thickness_px=1.8,
            intensity=lambda: 0.1 + 0.3 * f.energy,
        )
    )
    weather = air.to(DisplaceModule, mode="noise", amount=lambda: 0.02 + 0.035 * f.mid, scale=2.2, speed=0.25)
    planet = limb.mix(weather, amount=1.0, op=CompositeOp.ADD)
    # Magnified from the top edge, which puts the centre of the rings below the frame. The horizon rises
    horizon = planet.to(
        TransformModule,
        scale=(0.55, 0.55),
        pivot=(0.66, 1.0),
        translate=(0.0, lambda: 0.04 - 0.08 * min(current_frame().t / 45.0, 1.0)),
    )
    colour = horizon.to(PaletteModule, palette=lambda: WORLDS[f.section % 4], contrast=1.7)
    out = colour.finish(exposure=0.3)

    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
