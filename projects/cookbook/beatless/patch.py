"""Beatless: a slow sea of thin strata, moved by a drone with no drums at all."""

from pathlib import Path

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    # A 40 s chord with swells and no percussion, so there is no beat to follow: only levels
    audio = AudioFileInput(str(Path(__file__).with_name("drone.ogg")))
    f = AudioFeatures(audio)

    strata = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="strata",
            shape="line",
            count=23,
            radius=1.2,
            spread=lambda: 0.011 + 0.011 * f.energy,
            thickness_px=1.2,
            glow=0.12,
            intensity=lambda: 0.35 + 1.4 * f.energy,
        )
    )
    # Two slow warps of different sizes: a long swell, then eddies that grow with the upper notes
    swell = strata.to(
        DisplaceModule, name="swell", mode="noise", amount=lambda: 0.09 + 0.22 * f.energy, scale=1.2, speed=0.09
    )
    eddies = swell.to(
        DisplaceModule, name="eddies", mode="noise", amount=lambda: 0.01 + 0.06 * f.mid, scale=3.5, speed=0.05
    )
    # Set low, with black sky above
    sea = eddies.to(TransformModule, translate=(0.0, 0.17))
    colour = sea.to(PaletteModule, palette=["#101a3c", "#4f7f9e", "#eef2e8"], contrast=1.6)
    out = colour.finish(exposure=0.4, grain=0.35)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
