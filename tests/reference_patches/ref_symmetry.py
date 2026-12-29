"""Nested triangles through a turning kaleidoscope."""

from oblique import ObliquePatch
from oblique.modules.effects.symmetry import SymmetryModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    clock = [0.0]
    triangles = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            shape="polygon",
            sides=3,
            count=9,
            radius=0.46,
            spread=0.042,
            rotation=lambda: 7.0 + 2.0 * clock[0],
        )
    )
    out = triangles.to(SymmetryModule, rotation=lambda: 25.0 + 12.0 * clock[0]).finish()

    def tick(t: float):
        clock[0] = t
        return out

    return ObliquePatch(tick_callback=tick)
