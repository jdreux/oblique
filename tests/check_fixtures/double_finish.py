"""A finished picture is finished again."""

from oblique import ObliquePatch
from oblique.modules.effects.grade import GradeModule
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    source = patch(width, height).tick_callback(0.0)
    finished = source.finish().to(GradeModule)
    return ObliquePatch(tick_callback=lambda t: finished)
