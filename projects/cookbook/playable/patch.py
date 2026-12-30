"""Playable: a lattice of points under six MIDI knobs, with four presets that make four different pictures."""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch, controls, midi_map
from oblique.core.frame import current_frame
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.symmetry import SymmetryModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

# MIDI CC to key: the knobs worth riding
KNOBS = {
    20: "dots.count",
    21: "dots.spread",
    22: "warp.amount",
    23: "warp.scale",
    24: "fold.segments",
    25: "colour.shift",
}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    dots = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="dots",
            shape=lambda: "dot" if f.groove > 0.5 else "grid",
            count=21,
            spread=0.04,
            glow=0.0,
            thickness_px=lambda: 1.0 + 1.6 * f.kick,
            intensity=lambda: 1.3 + 0.9 * f.kick,
            rotation=lambda: 3.0 * current_frame().t,
        )
    )
    warp = dots.to(DisplaceModule, name="warp", mode="noise", amount=0.05, scale=1.6, speed=0.15)
    fold = warp.to(SymmetryModule, name="fold", segments=5, rotation=lambda: 4.0 * current_frame().t)
    # Without drums the points join into a mesh and the whole lattice twists into rings
    ripple = fold.to(
        DisplaceModule,
        name="ripple",
        mode="radial",
        scale=3.0,
        speed=0.4,
        amount=lambda: 0.01 * f.kick if f.groove > 0.5 else 0.12,
    )
    colour = ripple.to(
        PaletteModule, name="colour", palette=["#ff3b1f", "#ffc070", "#f4efe2", "#6cc4ff"], contrast=1.0, shift=0.1
    )
    out = colour.finish(exposure=0.4)

    controls(dots, warp, fold, colour, group="play")
    for cc, key in KNOBS.items():
        midi_map(cc, key)

    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
