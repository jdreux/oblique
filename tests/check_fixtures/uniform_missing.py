"""The shader reads a uniform that Python never sets."""

from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, "uniform_missing.frag")
