"""Nothing moves."""

from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, "static.frag")
