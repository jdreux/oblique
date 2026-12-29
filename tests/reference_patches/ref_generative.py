"""One generative module with no audio."""

from oblique import ObliquePatch
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    manifold = CalabiYau(CalabiYauParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: manifold)
