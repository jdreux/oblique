"""Raster: a face printed with the sums of Ratio. Each kick takes another fraction, each hat opens it by a step.

Any picture can stand where ``face`` does: a video, a field, the waveform. ``share`` is how dense the print is.
"""

from oblique import AudioFeatures, Ease, ObliquePatch, Score
from oblique.core.paths import package_root
from oblique.modules.composition.framing import FramingModule
from oblique.modules.core.media_module import MediaModule, MediaParams
from oblique.modules.generative.ratio import RatioModule
from projects.precise.track import audio_input

HEAD = package_root().parent / "projects/studies/head.png"
FRACTIONS = ((1, 3), (2, 5), (1, 4), (3, 7), (1, 6), (3, 8))
CELLS = (((3, 3), (0, 0)), ((2, 30), (0, 2)), ((8, 2), (1, 0)))  # and gaps, by bar


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = audio_input()
    f = AudioFeatures(audio)
    score = Score(f)
    near = Ease(1.0, 2.0)

    def form() -> tuple:
        return CELLS[f.kick_count // 4 % len(CELLS)] if score.drums else CELLS[0]

    face = MediaModule(MediaParams(width=width, height=height, name="face", file_path=str(HEAD)))
    out = face.to(
        FramingModule,
        name="camera",
        look_at=(0.05, 0.1),
        place=(0.0, 0.0),
        zoom=lambda: near.to(1.9 if score.drums else 1.1),
    ).to(
        RatioModule,
        name="print",
        share=2.0,
        fraction=lambda: FRACTIONS[f.kick_count % len(FRACTIONS)],
        offset=lambda: 7 * (f.hat_count % 16 - 4),
        cell=lambda: form()[0],
        gap=lambda: form()[1],
        center=(0.0, 0.0),
    )
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
