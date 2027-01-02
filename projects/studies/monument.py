"""Monument: the tower of brief 06, whose 36 edges were 36 modules and over 90 passes. Here they are two lists."""

import math

from oblique import AudioFeatures, AudioFileInput, CompositeOp, Ease, ObliquePatch, Score
from oblique.core.frame import current_frame
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.strokes import StrokesModule, StrokesParams

LEVELS = 5
# Half diagonal, height and turn (degrees) of each storey, bottom to top
PRISM = ([0.66] * 5, [-1.3, -0.65, 0.0, 0.65, 1.3], [0] * 5)
OBELISK = ([1.05, 0.82, 0.62, 0.44, 0.27], [-1.3, -0.66, -0.02, 0.64, 1.34], [0, 18, 36, 54, 72])
UNFOLDED = ([0.6, 1.0, 1.3, 0.9, 0.5], [-1.35, -0.75, -0.04, 0.68, 1.34], [0, -45, 0, 45, 0])
HOURGLASS = ([1.05, 0.58, 0.30, 0.58, 0.95], [-1.22, -0.62, 0.0, 0.6, 1.15], [0, 45, 90, 135, 180])


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    score = Score(f)
    now = [[Ease(value, 0.45) for value in row] for row in PRISM]
    struts = Ease(1.0, 0.45)

    def corner(level: int, i: int, swell: float = 1.0) -> tuple[float, float, float]:
        radius, up, turn = (row[level].value for row in now)
        a = math.radians(turn + 90.0 * i)
        return radius * swell * math.sin(a), up, radius * swell * math.cos(a)

    def stone() -> list:
        if score.drums:
            form = OBELISK if score.drop == 1 else HOURGLASS
        else:
            form = UNFOLDED if score.drop else PRISM
        for row, goal in zip(now, form):
            for ease, value in zip(row, goal):
                ease.to(value)
        light = struts.to(0.3 if form is UNFOLDED else 0.8)
        lean = 3 if form is HOURGLASS else 0
        rings = [(*corner(k, i), *corner(k, i + 1), 3.0, 1.0) for k in range(LEVELS) for i in range(4)]
        ups = [(*corner(k, i), *corner(k + 1, i + lean), 2.0, light) for k in range(LEVELS - 1) for i in range(4)]
        return rings + ups

    def struck() -> list:
        level = (f.kick_count - 1) % LEVELS
        swell = 1.0 + 0.16 * f.kick
        return [(*corner(level, i, swell), *corner(level, i + 1, swell), 5.0, 2.6 * f.kick) for i in range(4)]

    camera = dict(
        width=width, height=height, distance=4.0, tilt=lambda: 17.0 + 5.0 * math.sin(0.13 * current_frame().t)
    )
    turn = lambda: 20.0 + 9.0 * current_frame().t  # noqa: E731
    tower = StrokesModule(StrokesParams(**camera, name="stone", strokes=stone, orbit=turn, haze=0.7, intensity=1.5))
    kick = StrokesModule(StrokesParams(**camera, name="kick", strokes=struck, orbit=turn))
    cold = tower.to(PaletteModule, name="cold", palette=["#1b35c8", "#3f74ff", "#cfdcff", "#ffffff"])
    amber = kick.to(PaletteModule, name="amber", palette=["#ff5a00", "#ffb347"])
    out = amber.mix(cold, amount=1.0, op=CompositeOp.LIGHT).finish(exposure=0.4, fringe=0.1)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
