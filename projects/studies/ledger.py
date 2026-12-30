"""Ledger: Table from precise/, made of three blocks: numbers to a picture, the picture in figures, a cell read out.

Swap any one of them. ``FiguresModule`` for ``BitsModule(strips=39, column=20, depth=4)`` writes the same sound in
bars, and any other picture can stand where ``sound`` does.
"""

from oblique import AudioFeatures, ObliquePatch, Score
from oblique.modules.effects.figures import FiguresModule
from oblique.modules.effects.readout import ReadoutModule
from oblique.modules.generative.history import HistoryModule, HistoryParams
from projects.precise.track import STEP, audio_input

PLACES = ((0.35, 0.1), (-0.3, -0.25), (0.5, -0.2), (0.0, 0.25))


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = audio_input()
    f = AudioFeatures(audio, num_bands=96)
    score = Score(f)

    sound = HistoryModule(
        HistoryParams(width=width, height=height, name="sound", levels=lambda: f.spectrum, rate=2.0 / STEP)
    )
    out = sound.to(FiguresModule).to(
        ReadoutModule,
        values_texture=sound,
        hits=lambda: f.kick_count,
        place=lambda: PLACES[f.kick_count % len(PLACES)],
        show=lambda: score.drums,
    )
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
