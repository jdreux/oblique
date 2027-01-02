"""Colony: the dividing cells of brief 05, which took three painted pictures and 91 passes. Here nothing is painted."""

import math

from oblique import AudioFeatures, AudioFileInput, ObliquePatch, ramp
from oblique.core.frame import current_frame
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.generative.field import FieldModule, FieldParams
from oblique.modules.generative.strokes import StrokesModule, StrokesParams

SPLITS = [(2.0, 6.0, 0.25, 0.3), (8.0, 12.0, 0.19, 1.8), (15.0, 19.0, 0.13, 0.9)]  # from, to, how far, which way


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    size = dict(width=width, height=height)

    def bodies() -> list:
        """One soft body for every cell. Where two overlap their light adds up, so they part like drops."""
        t = current_frame().t
        cells = [(-0.18, 0.02)]
        wide = 620.0
        for n, (start, end, far, way) in enumerate(SPLITS):
            apart = ramp(t, start, end)
            if apart <= 0.0:
                break
            wide *= 1.0 - 0.24 * apart
            pairs = []
            for i, (x, y) in enumerate(cells):
                a = way + 0.9 * math.sin(i * 2.4 + n) + 0.1 * math.sin(0.3 * t + i)
                pairs += [(x + s * far * apart * math.cos(a), y + s * far * apart * math.sin(a)) for s in (-1, 1)]
            cells = pairs
        # Before it parts, a pair lies on one place and would be twice as bright
        light = 0.62 / 2 ** (len(SPLITS) and sum(1.0 - ramp(t, a, a + 1.2) for a, *_ in SPLITS if t > a))
        return [(x, y, x, y, wide * (1.0 + 0.06 * f.bass), light) for x, y in cells]

    field = StrokesModule(StrokesParams(**size, name="bodies", strokes=bodies, softness=1.0, add=True))
    body = field.to(DisplaceModule, name="quiver", amount=0.05, scale=3.0, speed=0.25)
    plasm = FieldModule(FieldParams(**size, name="plasm", kind="grain", scale=9.0, detail=4.0, level=0.6, warp=0.4))
    lit = plasm.to(ReliefModule, name="lamp", lamp=(-0.9, 0.6), reach=1.6, gloss=0.75, ground=0.25)
    cells = lit.to(
        MatteModule,
        name="skin",
        matte_texture=body,
        level=0.42,
        feather=0.1,
        edge=lambda: 0.5 + 1.2 * f.kick,
        edge_px=5.0,
    )
    colour = cells.to(PaletteModule, palette=["#011318", "#06505a", "#12a596", "#7af0cf", "#f1fff6"], contrast=1.15)
    out = colour.finish(exposure=0.9, vignette=0.5)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
