"""A module with nested ``TexturePass``: ``BloomGradeModule`` over a source."""

from oblique import ObliquePatch
from oblique.modules.effects.bloom_grade import BloomGradeModule
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    cube = RotatingCube(RotatingCubeParams(width=width, height=height, cube_size=0.5, edge_width=4.0))
    # Grain is noise: it would swell the stored PNGs and differ between machines.
    graded = cube.to(BloomGradeModule, bloom=1.5, grain=0.0)
    return ObliquePatch(tick_callback=lambda t: graded)
