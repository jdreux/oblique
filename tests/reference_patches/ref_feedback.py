"""``FeedbackModule``, so state carries between frames."""

from oblique import ObliquePatch
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    cube = RotatingCube(RotatingCubeParams(width=width, height=height, speed=3.0, cube_size=0.4))
    trails = cube.to(FeedbackModule, feedback_strength=0.9, direction=(0.004, 0.002))
    return ObliquePatch(tick_callback=lambda t: trails)
