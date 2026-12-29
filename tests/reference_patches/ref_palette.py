"""Nested polygons in ice with a ring in a custom accent, through PaletteModule."""

from oblique import CompositeOp, ObliquePatch
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    clock = [0.0]
    nest = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            shape="polygon",
            count=16,
            radius=0.43,
            spread=0.022,
            rotation=lambda: 3.0 + 4.0 * clock[0],
        )
    )
    core = ShapesModule(ShapesParams(width=width, height=height, count=1, radius=0.05, thickness_px=4.0, intensity=2.0))
    accent = core.to(PaletteModule, palette=["#ff3a12", "#ff8a3d"], name="accent")
    cold = nest.to(PaletteModule, palette="ice", shift=lambda: -0.18 + 0.1 * clock[0])
    out = cold.mix(accent, amount=1.0, op=CompositeOp.ADD).finish()

    def tick(t: float):
        clock[0] = t
        return out

    return ObliquePatch(tick_callback=tick)
