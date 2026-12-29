"""Python sets a uniform that the shader never reads."""

from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, uniforms=lambda t: {"u_unused": 1.0})
