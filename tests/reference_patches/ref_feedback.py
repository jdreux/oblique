"""``FeedbackModule``, so state carries between frames."""

from oblique import ObliquePatch
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    surface = CalabiYau(CalabiYauParams(width=width, height=height, speed=3.0, scale=0.4))
    trails = surface.to(FeedbackModule, feedback_strength=0.9, direction=(0.004, 0.002))
    return ObliquePatch(tick_callback=lambda t: trails)
