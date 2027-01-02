"""The shader does not compile."""

from tests.check_fixtures.common import patch


def oblique_patch(width: int, height: int):
    return patch(width, height, "shader_compile.frag")
