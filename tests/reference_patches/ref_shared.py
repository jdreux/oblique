"""One source feeding two branches that are mixed."""

from oblique import CompositeOp, ObliquePatch
from oblique.modules.effects.barrel_distortion import BarrelDistortionModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    source = CalabiYau(CalabiYauParams(width=width, height=height, scale=0.7))
    bulged = source.to(BarrelDistortionModule, strength=0.8)
    inverted = source.to(LevelModule, invert=True, contrast=0.8)
    mixed = bulged.mix(inverted, amount=0.5, op=CompositeOp.DIFFERENCE)
    return ObliquePatch(tick_callback=lambda t: mixed)
