"""Tunnel: feedback with zoom. One small frame, echoed larger and later, becomes a corridor."""

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.echo import EchoModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    now = [0.0]

    gate = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="gate",
            shape=lambda: "polygon" if f.groove > 0.5 else "ring",
            sides=4,
            count=2,
            spread=0.016,
            # A kick makes the newest frame larger, and the echoes carry that swell down the corridor
            radius=lambda: 0.12 + 0.11 * f.kick + 0.04 * f.mid * (f.groove < 0.5),
            rotation=lambda: 4.0 * now[0] + 8.0 * f.kick,
            thickness_px=lambda: 0.7 + 1.0 * f.kick,
            intensity=lambda: 0.8 + 2.5 * f.kick,
        )
    )
    corridor = gate.to(
        EchoModule,
        name="corridor",
        taps=8,
        interval=lambda: 0.12 if f.groove > 0.5 else 0.4,
        zoom=1.24,
        rotate=lambda: 9.0 if f.groove > 0.5 else 2.0,
        decay=0.86,
        sim_scale=0.6,
    )
    colour = corridor.to(PaletteModule, palette="ultraviolet", contrast=1.5)
    # Looking down it from one side: the vanishing point moves off centre and the near frames leave the picture
    out = colour.to(TransformModule, scale=(0.82, 0.82), pivot=(0.95, 0.75)).finish(
        exposure=lambda: -0.1 + 1.1 * f.kick
    )

    def tick(t: float):
        now[0] = t
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
