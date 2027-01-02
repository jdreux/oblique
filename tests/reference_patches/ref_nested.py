"""A module with nested ``TexturePass``: ``BloomGradeModule`` over a source."""

from oblique import ObliquePatch
from oblique.modules.effects.bloom_grade import BloomGradeModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    surface = CalabiYau(CalabiYauParams(width=width, height=height, scale=0.5))
    # Grain is noise: it would swell the stored PNGs and differ between machines.
    graded = surface.to(BloomGradeModule, bloom=1.5, grain=0.0)
    return ObliquePatch(tick_callback=lambda t: graded)
