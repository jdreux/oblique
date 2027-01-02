"""Raises between 5 and 8 seconds, for checking that a show goes on. Not in ``reference_names()``."""

from oblique import BaseAVModule, ObliquePatch
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    surface = CalabiYau(CalabiYauParams(width=width, height=height))

    def tick(t: float) -> BaseAVModule:
        if 5.0 <= t < 8.0:
            raise ValueError("ref_faulty raises from 5 to 8 seconds")
        return surface

    return ObliquePatch(tick_callback=tick)
