"""Takes 30 ms of CPU time per frame at 1080p and nothing below it."""

import time

from oblique import ObliquePatch
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    scene = patch(width, height)

    def tick(t: float):
        if width >= 1920:
            time.sleep(0.03)
        return scene.tick_callback(t)

    return ObliquePatch(tick_callback=tick)
