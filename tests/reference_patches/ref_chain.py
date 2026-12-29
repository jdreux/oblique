"""A source through ``.to()`` twice, then ``.mix()``."""

from oblique import CompositeOp, ObliquePatch
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams
from oblique.modules.utility.transform import TransformModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    source = CalabiYau(CalabiYauParams(width=width, height=height, scale=0.6))
    cube = RotatingCube(RotatingCubeParams(width=width, height=height, cube_size=0.5, edge_width=3.0))
    chain = (
        source.to(TransformModule, scale=(1.4, 1.4), angle=30.0)
        .to(LevelModule, contrast=1.3, gamma=1.2)
        .mix(cube, amount=0.6, op=CompositeOp.SCREEN)
    )
    return ObliquePatch(tick_callback=lambda t: chain)
