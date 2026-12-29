"""The last module draws linear light."""

from oblique import ObliquePatch
from oblique.modules.effects.bloom import BloomModule
from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    source = patch(width, height).tick_callback(0.0)
    bloom = source.to(BloomModule)
    return ObliquePatch(tick_callback=lambda t: bloom)
