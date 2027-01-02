"""All of ShapesModule's shapes, side by side in layers."""

from oblique import CompositeOp, ObliquePatch
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    clock = [0.0]

    def layer(shape: str, **values):
        return ShapesModule(ShapesParams(width=width, height=height, shape=shape, name=shape, **values))

    nest = layer("polygon", count=10, spread=0.03, rotation=lambda: 3.0 + 6.0 * clock[0])
    out = (
        nest.mix(layer("ring", count=2, radius=0.47, spread=0.02, intensity=3.0), amount=1.0, op=CompositeOp.ADD)
        .mix(layer("line", count=3, radius=0.8, spread=0.45, glow=0.0), amount=1.0, op=CompositeOp.ADD)
        .mix(layer("grid", count=4, spread=0.3, intensity=0.1), amount=1.0, op=CompositeOp.ADD)
        .mix(layer("dot", count=8, spread=0.13, thickness_px=4.0), amount=1.0, op=CompositeOp.ADD)
        .finish()
    )

    def tick(t: float):
        clock[0] = t
        return out

    return ObliquePatch(tick_callback=tick)
