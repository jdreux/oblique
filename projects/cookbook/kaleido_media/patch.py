"""Kaleido media: a still picture folded into a turning rosette, so one photo becomes a moving mandala."""

from pathlib import Path

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.media_module import MediaModule, MediaParams
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.symmetry import SymmetryModule
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    now = [0.0]

    still = MediaModule(
        MediaParams(
            width=width, height=height, file_path=str(Path(__file__).with_name("still.png")), aspect_mode="cover"
        )
    )
    # The slow journey: which part of the still is under the mirrors
    roam = still.to(
        TransformModule,
        scale=(0.55, 0.55),
        angle=lambda: 5.0 * now[0],
        translate=(lambda: 0.12 * (now[0] % 47) / 47 - 0.06, 0.0),
    )
    rose = roam.to(
        SymmetryModule,
        name="rose",
        mode="kaleido",
        segments=lambda: 12 if f.groove > 0.5 else 4,
        rotation=lambda: 3.0 * now[0],
    )
    # A kick sends one ring of distortion through the whole rosette
    ripple = rose.to(DisplaceModule, mode="radial", amount=lambda: 0.04 * f.kick, scale=5.0, speed=2.0)
    colour = ripple.to(PaletteModule, palette=["#04202a", "#1f9c94", "#f2e9d0"], contrast=1.6)
    out = colour.finish(exposure=lambda: 0.8 + 0.9 * f.kick, vignette=0.8)

    def tick(t: float):
        now[0] = t
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
