"""Interference: the sound in binary over rings of whole numbers. Where both are white, the picture is black.

``CompositeOp.DIFFERENCE`` keeps two hard pictures hard. Either side can be swapped for the figures of ledger.py.
"""

from oblique import AudioFeatures, CompositeOp, ObliquePatch
from oblique.modules.audio_reactive.waveform import WaveformModule, WaveformParams
from oblique.modules.effects.bits import BitsModule
from oblique.modules.generative.ratio import RatioModule, RatioParams
from projects.precise.track import audio_input


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = audio_input()
    f = AudioFeatures(audio)

    sound = WaveformModule(WaveformParams(width=width, height=height, name="sound", audio_input=audio))
    bars = sound.to(BitsModule, name="bars", signed=True)
    rings = RatioModule(
        RatioParams(
            width=width,
            height=height,
            name="rings",
            offset=lambda: 1 + f.kick_count % 8,
            center=lambda: (0.44 * (f.kick_count // 4 % 3 - 1), 0.0),
        )
    )
    out = bars.mix(rings, amount=1.0, op=CompositeOp.DIFFERENCE)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
