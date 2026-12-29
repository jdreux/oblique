"""The tick raises after one second."""

from oblique import ObliquePatch
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    scene = patch(width, height)

    def tick(t: float):
        if t > 1.0:
            raise ValueError("the second scene is not ready")
        return scene.tick_callback(t)

    return ObliquePatch(tick_callback=tick)
