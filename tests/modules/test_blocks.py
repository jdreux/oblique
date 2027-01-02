"""The building blocks learnt from the patches: strokes, field, growth, relief, water, fronts, tear, matte, framing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from oblique import BaseAVModule, BaseAVParams, CompositeOp
from oblique.core.registry import discover_modules
from oblique.modules.composition.framing import FramingModule
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.fronts import FrontsModule, FrontsParams, padded_ages
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.effects.tear import TearModule
from oblique.modules.effects.water import WaterModule
from oblique.modules.generative.field import KINDS, FieldModule, FieldParams
from oblique.modules.generative.growth import RULES, GrowthModule, GrowthParams
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from oblique.modules.generative.strokes import StrokesModule, StrokesParams, stroke_table
from oblique.modules.utility.transform import TransformModule
from tests.module_bar import assert_module_bar, lines
from tests.modules.test_library_audit import render

W, H = 320, 180
SQUARE = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]
FLOOR = [(*SQUARE[i - 1], *SQUARE[i], 6.0, 1.0) for i in range(4)]


class Flat(BaseAVModule):
    """One brightness everywhere."""

    frag_shader_path = str(Path(__file__).with_name("field.frag"))

    def __init__(self, width: int, height: int, level: float = 1.0) -> None:
        super().__init__(BaseAVParams(width=width, height=height))
        self.level = level

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_level": self.level, "u_ramp": 0}


def strokes(w: int, h: int, rows, **values) -> StrokesModule:
    return StrokesModule(StrokesParams(width=w, height=h, strokes=rows, **values))


def field(w: int, h: int, **values) -> FieldModule:
    return FieldModule(FieldParams(width=w, height=h, **values))


def growth(w: int, h: int, **values) -> GrowthModule:
    return GrowthModule(GrowthParams(width=w, height=h, **{"rows": 90, **values}))


def disc(w: int, h: int, radius: float = 0.25, **values) -> ShapesModule:
    return ShapesModule(
        ShapesParams(width=w, height=h, **{"count": 1, "radius": radius, "fill": 1.0, "glow": 0.0, **values})
    )


def light(build: Callable[[int, int], BaseAVModule], count: int = 1) -> np.ndarray:
    """Red of the last frame, with the first row at the top."""
    return render(build, W, H, count=count)[::-1, :, 0]


def middle(picture: np.ndarray) -> tuple[float, float]:
    """Where its light is on average, right and up from the middle of the frame, in frame heights."""
    y, x = np.mgrid[0 : picture.shape[0], 0 : picture.shape[1]]
    total = picture.sum()
    return float((picture * (x + 0.5)).sum() / total - W / 2) / H, float(
        H / 2 - (picture * (y + 0.5)).sum() / total
    ) / H


# -- the module bar -------------------------------------------------------------

_BAR: dict[str, Callable[[int, int], BaseAVModule]] = {
    "StrokesModule": lambda w, h: strokes(w, h, FLOOR, distance=4.0, tilt=25.0, orbit=20.0, haze=0.2),
    "FieldModule": lambda w, h: field(w, h, detail=3.0, warp=0.5),
    "GrowthModule": lambda w, h: growth(w, h, speed=30.0),
    "ReliefModule": lambda w, h: field(w, h, detail=2.0).to(ReliefModule),
    "WaterModule": lambda w, h: disc(w, h, 0.2).to(WaterModule, horizon=-0.1, scale=0.5, drops=[0.5]),
    "FrontsModule": lambda w, h: FrontsModule(FrontsParams(width=w, height=h, ages=[0.1, 0.4])),
    "TearModule": lambda w, h: disc(w, h).to(TearModule, amount=0.3, share=0.6, bands=9.0),
    "MatteModule": lambda w, h: lines(w, h).to(MatteModule, matte_texture=field(w, h, detail=2.0), edge=1.0),
    "FramingModule": lambda w, h: disc(w, h).to(FramingModule, zoom=1.5, look_at=(0.1, 0.0), angle=20.0),
}


@pytest.mark.extended
@pytest.mark.parametrize("name", sorted(_BAR))
def test_module_bar(name: str) -> None:
    assert_module_bar(_BAR[name])


# How to build a module so that the value under test can show
_PROBES: dict[str, Callable[[int, int, dict], BaseAVModule]] = {
    "StrokesModule": lambda w, h, v: strokes(
        w, h, [*FLOOR, (0, -1, 0, 0, 1, 0, 9.0, 0.7)], **{"distance": 4.0, "tilt": 25.0, **v}
    ),
    "FieldModule": lambda w, h, v: field(w, h, **{"stretch": 3.0, "warp": 0.2, **v}),
    "GrowthModule": lambda w, h, v: growth(w, h, **v),
    "ReliefModule": lambda w, h, v: disc(w, h, 0.15).to(ReliefModule, **v),
    "WaterModule": lambda w, h, v: disc(w, h).to(WaterModule, **{"drops": [0.6], **v}),
    "FrontsModule": lambda w, h, v: disc(w, h).to(FrontsModule, **{"ages": [0.15], **v}),
    "TearModule": lambda w, h, v: disc(w, h, 0.4).to(TearModule, **{"amount": 0.3, "share": 0.6, **v}),
    "MatteModule": lambda w, h, v: Flat(w, h).to(
        MatteModule, **{"matte_texture": disc(w, h, glow=1.0), "edge": 1.0, "level": 0.2, **v}
    ),
    "FramingModule": lambda w, h, v: disc(w, h, 0.1, spread=0.05, center=(0.1, 0.05), shape="polygon", sides=3).to(
        FramingModule, **{"zoom": 1.2, **v}
    ),
}
# Ends of a range that happen to look the same, such as a full turn
_ENDS = {
    "angle": (0.0, 90.0),
    "orbit": (0.0, 40.0),
    "speed": (0.0, 4.0),
    "pattern": (0, 1),
    "look_at": (0.0, 0.2),
    "place": (0.0, 0.2),
    "center": (0.0, 0.2),
    "drift": (0.0, 0.4),
    "drop_at": (1.5, 4.0),
    "lamp": (0.2, 0.4),
    "rows": (90, 180),
    "distance": (3.0, 6.0),
    "zoom": (0.5, 2.0),
    "horizon": (-0.2, 0.1),
    "level": (0.2, 0.7),
}


def _values() -> list[tuple[str, str]]:
    specs = discover_modules()
    return [(name, p.name) for name in _BAR for p in specs[name].params if p.min is not None]


@pytest.mark.extended
@pytest.mark.parametrize(("name", "value"), _values())
def test_every_value_changes_the_picture(name: str, value: str) -> None:
    spec = next(p for p in discover_modules()[name].params if p.name == value)
    low, high = _ENDS.get(value, (spec.min, spec.max))
    if isinstance(spec.default, tuple):
        low, high = (low, low), (high, high)
    a, b = (render(lambda w, h, v=v: _PROBES[name](w, h, {value: v}), W, H, count=6) for v in (low, high))
    assert np.abs(a - b).max() > 0.02, f"{name}.{value} has no effect"


# -- strokes --------------------------------------------------------------------


def test_strokes_are_placed_in_frame_heights() -> None:
    picture = light(lambda w, h: strokes(w, h, [(0.4, 0.2, 0.4, 0.2, 30.0, 1.0)]))

    assert middle(picture) == pytest.approx((0.4, 0.2), abs=0.01)
    assert (picture > 0.5).sum() == pytest.approx(np.pi * 3.0**2, rel=0.2)  # 30 px of 900 are 6 of 180


def test_a_stroke_carries_its_own_light() -> None:
    rows = [(-0.4, 0.0, -0.4, 0.0, 40.0, 0.25), (0.4, 0.0, 0.4, 0.0, 40.0, 3.0)]
    picture = light(lambda w, h: strokes(w, h, rows))

    assert picture[:, : W // 2].max() == pytest.approx(0.25, abs=0.01)
    assert picture[:, W // 2 :].max() == pytest.approx(3.0, abs=0.01)


def test_strokes_add_up_only_when_asked() -> None:
    cross = [(-0.3, 0.0, 0.3, 0.0, 30.0, 1.0), (0.0, -0.3, 0.0, 0.3, 30.0, 1.0)]

    assert light(lambda w, h: strokes(w, h, cross)).max() == pytest.approx(1.0, abs=0.01)
    assert light(lambda w, h: strokes(w, h, cross, add=True)).max() == pytest.approx(2.0, abs=0.02)


def test_perspective_makes_the_near_side_wider() -> None:
    picture = light(lambda w, h: strokes(w, h, FLOOR, distance=4.0, tilt=30.0))
    lit = [np.flatnonzero(row > 0.3) for row in picture]
    spans = [row[-1] - row[0] for row in lit if len(row) > 40]

    assert spans[-1] > 1.3 * spans[0]  # the row nearest to the viewer is lowest


def test_strokes_behind_the_camera_are_not_drawn() -> None:
    behind = [(-1.0, 0.0, 9.0, 1.0, 0.0, 9.0, 20.0, 1.0)]
    assert light(lambda w, h: strokes(w, h, behind, distance=4.0)).max() == 0.0


def test_a_function_gives_new_strokes_every_frame() -> None:
    calls: list[int] = []

    def rows() -> list:
        calls.append(1)
        return [(0.0, 0.0, 0.0, 0.0, 40.0, 1.0)] * (len(calls) % 2)

    assert light(lambda w, h: strokes(w, h, rows), count=1).max() > 0.9
    calls.clear()
    assert light(lambda w, h: strokes(w, h, rows), count=2).max() == 0.0


def test_a_wrong_stroke_fails_when_the_patch_is_built() -> None:
    with pytest.raises(ValueError, match="x0, y0, x1, y1, width_px, light"):
        strokes(W, H, [(0.0, 1.0, 2.0)])
    with pytest.raises(ValueError, match="at most 8192"):
        stroke_table(np.zeros((8193, 6)))


# -- field and growth -----------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_level_fills_the_frame(kind: str) -> None:
    low, high = (light(lambda w, h, v=v: field(w, h, kind=kind, level=v)).mean() for v in (0.3, 0.8))
    assert high > low + 0.1


def test_growth_spreads_from_where_it_is_planted() -> None:
    build = lambda w, h: growth(w, h, seed_texture=disc(w, h, 0.04, center=(-0.5, 0.2)), speed=40.0)  # noqa: E731
    early, late = light(build, count=4), light(build, count=40)

    assert middle(early) == pytest.approx((-0.5, 0.2), abs=0.06)
    assert (late > 0.2).sum() > 1.5 * (early > 0.2).sum()


def test_a_wound_is_empty() -> None:
    tissue = light(lambda w, h: growth(w, h, seed_texture=Flat(w, h), wound_texture=disc(w, h, 0.2)), count=6)
    y, x = np.mgrid[0:H, 0:W]
    assert tissue[np.hypot(x - W / 2, y - H / 2) < 0.15 * H].max() < 0.05


@pytest.mark.parametrize(
    ("build", "names"),
    [
        (lambda: growth(W, H, rule="nothing"), RULES),
        (lambda: field(W, H, kind="nothing"), KINDS),
    ],
)
def test_unknown_names_are_answered_with_the_known_ones(build, names) -> None:
    with pytest.raises(ValueError, match=", ".join(names)):
        build()


# -- light and water ------------------------------------------------------------


def test_the_lamp_lights_the_side_that_faces_it() -> None:
    def halves(x: float) -> tuple[float, float]:
        picture = light(lambda w, h: disc(w, h, 0.2).to(ReliefModule, lamp=(x, 0.0), ground=0.0, round_px=30.0))
        return picture[:, : W // 2].sum(), picture[:, W // 2 :].sum()

    left, right = halves(-0.8)
    assert left > 1.3 * right
    left, right = halves(0.8)
    assert right > 1.3 * left


def test_ridges_throw_shadows_on_the_ground() -> None:
    def lit(shadow: float) -> np.ndarray:
        return light(
            lambda w, h: disc(w, h, 0.1).to(ReliefModule, lamp=(-0.6, 0.0), lamp_height=0.15, depth=0.3, shadow=shadow)
        )

    behind = np.s_[H // 2 - 5 : H // 2 + 5, W // 2 + 25 : W // 2 + 45]
    assert lit(1.0)[behind].mean() < 0.5 * lit(0.0)[behind].mean()


def test_still_water_mirrors_and_leaves_what_stands_over_it() -> None:
    lamp = lambda w, h: disc(w, h, 0.05, center=(0.3, 0.1))  # noqa: E731
    picture = light(lambda w, h: lamp(w, h).to(WaterModule, horizon=0.0, swell=0.0, ripple=0.0, mirror=1.0))

    assert picture[: H // 2 - 2] == pytest.approx(light(lamp)[: H // 2 - 2], abs=0.02)
    below = np.where(np.arange(H)[:, None] > H // 2, picture, 0.0)
    assert middle(below) == pytest.approx((0.3, -0.1), abs=0.03)


# -- hits -----------------------------------------------------------------------


def test_a_front_is_as_far_as_its_age_says() -> None:
    picture = light(lambda w, h: FrontsModule(FrontsParams(width=w, height=h, ages=lambda: [0.4], speed=1.0, tail=0.0)))
    row = picture[H // 2, W // 2 :]
    assert int(row.argmax()) / H == pytest.approx(0.4, abs=0.02)


def test_fronts_show_their_input_only_where_they_pass() -> None:
    picture = light(lambda w, h: Flat(w, h).to(FrontsModule, ages=[0.2], speed=1.0, tail=0.0))
    assert picture[H // 2, W // 2] < 0.05 and picture[H // 2, W // 2 + round(0.2 * H)] > 0.2


def test_ages_are_eight_whatever_is_given() -> None:
    assert padded_ages(None) == [99.0] * 8
    assert padded_ages([0.5]) == [0.5] + [99.0] * 7
    assert padded_ages(range(20)) == [float(i) for i in range(8)]


def test_a_tear_moves_light_without_making_any() -> None:
    whole = light(disc)
    assert light(lambda w, h: disc(w, h).to(TearModule, amount=0.0, split=0.2)) == pytest.approx(whole, abs=0.02)

    torn = light(lambda w, h: disc(w, h).to(TearModule, amount=0.2, share=1.0, length=1.0))
    assert np.abs(torn - whole).max() > 0.9
    assert torn.sum() == pytest.approx(whole.sum(), rel=0.05)


def test_a_tear_holds_until_the_next_pattern() -> None:
    torn = lambda pattern: lambda w, h: disc(w, h).to(TearModule, amount=0.2, share=0.6, pattern=pattern)  # noqa: E731
    assert np.array_equal(light(torn(3), count=1), light(torn(3), count=5))
    assert np.abs(light(torn(3)) - light(torn(4))).max() > 0.9


# -- composition ----------------------------------------------------------------


def test_a_matte_shows_one_picture_in_the_other() -> None:
    cut = dict(matte_texture=disc(W, H, 0.2), feather=0.0)
    picture = light(lambda w, h: Flat(w, h, 0.8).to(MatteModule, under_texture=Flat(w, h, 0.1), **cut))
    assert picture[H // 2, W // 2] == pytest.approx(0.8, abs=0.01)
    assert picture[5, 5] == pytest.approx(0.1, abs=0.01)

    turned = light(lambda w, h: Flat(w, h, 0.8).to(MatteModule, matte_texture=disc(w, h, 0.2), invert=True))
    assert turned[H // 2, W // 2] == pytest.approx(0.0, abs=0.01)
    assert turned[5, 5] == pytest.approx(0.8, abs=0.01)


def test_framing_puts_the_place_looked_at_where_asked() -> None:
    for zoom, angle in ((1.0, 0.0), (2.5, 0.0), (1.5, 70.0)):
        picture = light(
            lambda w, h, zoom=zoom, angle=angle: disc(w, h, 0.03, center=(0.3, -0.2)).to(
                FramingModule, look_at=(0.3, -0.2), place=(-0.4, 0.1), zoom=zoom, angle=angle
            )
        )
        assert middle(picture) == pytest.approx((-0.4, 0.1), abs=0.01)


@pytest.mark.parametrize(
    "smaller",
    [lambda m: m.to(FramingModule, zoom=0.5), lambda m: m.to(TransformModule, scale=(2.0, 2.0))],
    ids=["framing", "transform"],
)
def test_a_smaller_picture_is_surrounded_by_opaque_black(smaller) -> None:
    pixels = render(lambda w, h: smaller(Flat(w, h)), W, H, count=1)
    assert pixels[H // 2, W // 2, :3].min() > 0.99
    assert pixels[2, 2, :3].max() == 0.0
    assert pixels[2, 2, 3] == 1.0  # so that a MULTIPLY keeps it black


def test_transform_can_fill_the_outside() -> None:
    corner = {
        outside: light(lambda w, h, o=outside: Flat(w, h).to(TransformModule, scale=(2.0, 2.0), outside=o))[2, 2]
        for outside in ("black", "mirror", "smear")
    }
    assert corner == {"black": 0.0, "mirror": pytest.approx(1.0), "smear": pytest.approx(1.0)}


def test_light_is_a_plain_sum_whatever_the_alpha() -> None:
    line = lambda w, h: disc(w, h, intensity=0.25)  # noqa: E731
    both = light(lambda w, h: line(w, h).mix(line(w, h), amount=1.0, op=CompositeOp.LIGHT))
    assert both == pytest.approx(2.0 * light(line), abs=0.01)
    half = light(lambda w, h: line(w, h).mix(Flat(w, h, 0.0), amount=0.5, op=CompositeOp.LIGHT))
    assert half == pytest.approx(0.5 * light(line), abs=0.01)


def test_shapes_can_be_placed_and_filled() -> None:
    assert middle(light(lambda w, h: disc(w, h, 0.05, center=(-0.5, 0.25)))) == pytest.approx((-0.5, 0.25), abs=0.01)
    assert light(disc)[H // 2, W // 2] == pytest.approx(1.0, abs=0.01)
    assert light(lambda w, h: disc(w, h, fill=0.0))[H // 2, W // 2] == pytest.approx(0.0, abs=0.01)


def test_an_edited_vertex_shader_is_compiled_again(tmp_path: Path) -> None:
    from oblique.core import renderer as gl
    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.core.oblique_patch import ObliquePatch
    from oblique.core.paths import resolve_asset_path

    for kind in ("vert", "frag"):
        source = Path(resolve_asset_path(f"modules/generative/shaders/strokes.{kind}")).read_text()
        (tmp_path / f"strokes.{kind}").write_text(source)
    module = strokes(64, 36, [(0.0, 0.0, 0.0, 0.0, 300.0, 1.0)])
    module.frag_shader_path = module.texture_pass.frag_shader_path = str(tmp_path / "strokes.frag")
    with HeadlessRenderer(ObliquePatch(tick_callback=lambda t: module), 64, 36) as renderer:
        assert renderer.render_frame(0.0)[..., 0].max() > 0.9
        vertex = tmp_path / "strokes.vert"
        good = vertex.read_text()
        vertex.write_text(good[: good.rindex("}")] + "    gl_Position = vec4(9.0, 9.0, 0.0, 1.0);\n}\n")
        assert gl.recompile_changed_shaders() == (1, [])
        assert renderer.render_frame(0.1)[..., 0].max() == 0.0

        vertex.write_text("#version 330 core\nbroken\n")
        count, errors = gl.recompile_changed_shaders()
        assert (count, [error.code for error in errors]) == (1, ["SHADER_COMPILE"])
        assert Path(errors[0].file).name == "strokes.vert"
