"""Which fields are numeric, what a set value does to them, and how a store survives a rebuild."""

import ast
import inspect
import json
import textwrap
from dataclasses import dataclass, fields
from typing import Any

import pytest

from oblique import BaseAVModule, BaseAVParams, param
from oblique.core.errors import ExitCode, ObliqueError
from oblique.core.frame import FrameContext, begin_frame, end_frame
from oblique.core.param_store import ParamStore, active_store, merge_values, module_name, use_store
from oblique.core.params import STRUCTURAL_FIELDS, numeric_fields
from oblique.core.registry import discover_modules
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.core.base_av_module import (
    ParamBool,
    ParamFloat,
    ParamFloatList,
    ParamInt,
    ParamStr,
    ParamTexture,
    _get_params_class,
)
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.utility.debug import DebugModule, DebugParams
from oblique.modules.utility.transform import TransformModule
from oblique.processing.base_processing_operator import BaseProcessingOperator


class Three(BaseProcessingOperator[float]):
    def compute(self, frame) -> float:
        return 3.0


@dataclass
class SampleParams(BaseAVParams):
    source: ParamTexture = None
    glow: ParamFloat = param(0.5, min=0.0, max=4.0, step=0.1, unit="px", doc="Glow.")
    count: ParamInt = 4
    flag: ParamBool = False
    offset: tuple[ParamFloat, ParamFloat] = (0.0, 0.25)
    cold: float = -2.0
    maybe: float | None = None
    text: ParamStr = "1"
    bands: ParamFloatList = ()
    op: CompositeOp = CompositeOp.ADD
    untyped: Any = 2


class SampleModule(BaseAVModule[SampleParams, dict]):
    frag_shader_path = "unused.frag"

    def prepare_uniforms(self, t):
        return {}


def sample(**values) -> SampleModule:
    return SampleModule(SampleParams(width=8, height=8, **values))


@pytest.fixture
def store():
    with use_store(ParamStore()) as store:
        yield store


def ranges(store: ParamStore) -> dict[str, tuple[float, float]]:
    return {entry.key: (entry.min, entry.max) for entry in store.all_entries()}


def test_numeric_fields_and_their_ranges(store):
    sample()
    assert ranges(store) == {
        "sample.glow": (0, 4),
        "sample.count": (0, 8),
        "sample.flag": (0, 1),
        "sample.offset.x": (0, 1),
        "sample.offset.y": (0, 1),
        "sample.cold": (-4, 1),
        "sample.untyped": (0, 4),
    }
    glow = next(store.all_entries())
    assert (glow.unit, glow.doc, glow.step, glow.kind, glow.default) == ("px", "Glow.", 0.1, "float", 0.5)


def test_a_fixed_value_is_replaced_and_untouched_until_then(store):
    module = sample()
    module.params.count = 6
    assert module.value("count") == 6
    module.params.glow = 0.9  # a patch may write its params in every tick
    assert module.value("glow") == 0.9

    for key, value in {"glow": 2, "count": 2.6, "flag": 1, "offset.y": 0.5}.items():
        store.set(f"sample.{key}", value)
    values = [module.value(name) for name in ("glow", "count", "flag", "offset")]

    assert values == [2.0, 3, True, (0.0, 0.5)]
    assert [type(value) for value in values[:3]] == [float, int, bool]


def test_a_bound_value_is_scaled(store):
    module = sample(glow=Three(), count=lambda: 5, flag=lambda: True, offset=(lambda: 0.5, 0.25), cold=lambda: 1.0)
    entries = {entry.name: entry for entry in store.all_entries()}
    assert {name for name, entry in entries.items() if entry.bound} == {"glow", "count", "flag", "offset.x", "cold"}
    assert (entries["glow"].default, entries["glow"].min, entries["glow"].max) == (1, 0, 2)
    assert module.value("glow") == 3.0 and module.value("offset") == (0.5, 0.25)

    for key, value in {"glow": 0.5, "count": 0.5, "flag": 0, "offset.x": 2, "offset.y": 1}.items():
        store.set(f"sample.{key}", value)

    assert module.value("glow") == 1.5
    assert module.value("count") == 2 and module.value("flag") is False
    assert module.value("offset") == (1.0, 1.0)


def test_a_function_that_returns_a_pair_is_scaled_as_two(store):
    module = sample(offset=lambda: (0.2, 0.4))
    store.set("sample.offset.y", 0.5)
    assert module.value("offset") == (0.2, 0.2)


def test_value_without_a_store():
    module = sample(glow=lambda: 0.3, offset=(lambda: 1.0, 2.0))
    assert active_store() is None and module.param_entries is None
    assert (module.value("glow"), module.value("offset"), module.value("text")) == (0.3, (1.0, 2.0), "1")


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        ("LevelModule", "level"),
        ("RGBShiftModule", "rgb_shift"),
        ("BandLines", "band_lines"),
        ("Module", "module"),
    ],
)
def test_default_names(cls, expected):
    assert module_name(type(cls, (), {})) == expected


def test_names_are_unique_in_creation_order(store):
    source = sample()
    chain = source.to(TransformModule).to(LevelModule, name="grade").to(LevelModule).to(LevelModule, name="grade")
    mixed = chain.mix(sample(), name="blend")
    names = {entry.module for entry in store.all_entries()}
    assert names == {"sample", "transform", "grade", "level", "grade_2", "sample_2", "blend"}
    assert mixed.name == "blend" and chain.name == "grade_2"

    with pytest.raises(ValueError, match="module name"):
        sample(name="a.b")


def test_a_module_built_while_a_frame_is_drawn_adds_no_keys(store):
    begin_frame(FrameContext(index=0, t=0.0, dt=0.0, fps=30.0, audio_time=0.0, seed=0, mode="offline"))
    try:
        sample()
    finally:
        end_frame()
    assert len(store) == 0


def test_apply_names_the_closest_keys(store):
    sample()
    with pytest.raises(ObliqueError) as caught:
        store.apply({"sample.glow": 1.0, "sample.glwo": 1.0})
    assert (caught.value.code, caught.value.exit_code) == ("PARAM_UNKNOWN", ExitCode.USAGE)
    assert len(caught.value.details["closest"]) == 3 and "sample.glow" in caught.value.hint
    assert store.get("sample.glow") == 0.5  # nothing was set


@pytest.mark.parametrize(
    ("key", "value"),
    [("glow", 4.1), ("glow", -0.1), ("glow", float("nan")), ("flag", 0.5), ("count", 2.5), ("maybe_not", 3)],
)
def test_apply_refuses_what_is_out_of_range(store, key, value):
    sample(glow=2.0, count=lambda: 1)
    code = "PARAM_UNKNOWN" if key == "maybe_not" else "PARAM_OUT_OF_RANGE"
    with pytest.raises(ObliqueError) as caught:
        store.apply({f"sample.{key}": value})
    assert caught.value.code == code


def test_a_rebuild_keeps_what_was_set():
    store = ParamStore()
    with store.rebuild():
        sample(cold=1.0)
        store.register("size", group="custom", default=0.5)
    store.set("sample.glow", 2.0)
    store.set("sample.count", 7)
    store.set("custom.size", 0.0)

    with store.rebuild():
        module = sample(cold=0.25, count=lambda: 2)
        store.register("size", group="custom", default=0.5)

    assert module.name == "sample"  # not sample_2
    assert module.value("glow") == 2.0 and module.value("cold") == 0.25
    assert module.value("count") == 2  # 7 was a count, and would now be a factor
    assert store.get("custom.size") == 0.0


def test_a_failed_rebuild_changes_nothing():
    store = ParamStore()
    with store.rebuild():
        module = sample()
    store.set("sample.glow", 2.0)

    with pytest.raises(ZeroDivisionError):
        with store.rebuild():
            sample(name="other")
            raise ZeroDivisionError

    store.set("sample.glow", 3.0)
    assert module.value("glow") == 3.0 and "other.glow" not in store
    assert active_store() is None


def test_a_rebuild_that_is_not_kept_changes_nothing():
    store = ParamStore()
    with store.rebuild():
        module = sample()
    store.set("sample.glow", 2.0)
    with store.rebuild(keep=False):
        assert sample().value("glow") == 2.0
        sample(name="other")
    store.set("sample.glow", 3.0)
    assert module.value("glow") == 3.0 and "other.glow" not in store


def test_a_rebuild_reads_params_changed_after_the_module_was_built():
    store = ParamStore()
    with store.rebuild():
        module = sample()
        store.show(module, "panel")
        module.params.glow = lambda: 0.5
        module.params.cold = 0.5
    entries = {entry.name: entry for entry in store.all_entries()}
    assert entries["glow"].bound and entries["glow"].shown and entries["glow"].group == "panel"
    assert entries["cold"].default == 0.5


def test_saved_values_are_those_that_were_set(tmp_path):
    store = ParamStore()
    with store.rebuild():
        sample()
    store.set("sample.glow", 2.0)
    store.save(tmp_path / "set.json")
    assert merge_values(None, str(tmp_path / "set.json")) == {"sample.glow": 2.0}
    assert merge_values({"sample.glow": 3.0}, str(tmp_path / "set.json")) == {"sample.glow": 3.0}


@pytest.mark.parametrize("text", [None, "{", "[1]", json.dumps({"a.b": "x"})])
def test_a_bad_params_file(tmp_path, text):
    path = tmp_path / "set.json"
    if text is not None:
        path.write_text(text)
    with pytest.raises(ObliqueError) as caught:
        merge_values({}, str(path))
    assert caught.value.code == "PARAM_FILE_INVALID" and caught.value.exit_code == ExitCode.USAGE


def test_transform_follows_functions(store):
    module = TransformModule(
        TransformModule.__init__.__annotations__["params"](
            width=8, height=8, input_texture=lambda: None, angle=lambda: 90.0, translate=(lambda: 0.5, 0.0)
        )
    )
    turned = module._build_transform_matrix()
    assert turned[0][1] == pytest.approx(-1.0) and turned[0][2] == pytest.approx(1.5)
    store.set("transform.angle", 0.0)
    assert module._build_transform_matrix()[0][1] == pytest.approx(0.0)


def test_every_field_marked_with_a_range_is_numeric():
    for spec in discover_modules().values():
        params_cls = _params_class(spec)
        ranged = {field.name for field in fields(params_cls) if "min" in field.metadata}
        assert ranged <= {numeric.name for numeric in numeric_fields(params_cls)}, spec.name


def _module_class(spec) -> type:
    path, _, name = spec.module_class.rpartition(".")
    return getattr(__import__(path, fromlist=[name]), name)


def _params_class(spec) -> type:
    return _get_params_class(_module_class(spec))


@pytest.mark.parametrize("name", sorted(discover_modules()))
def test_modules_read_numbers_through_value(name):
    """Anything else would not see what was set from outside. Only __init__ may read a param directly."""
    spec = discover_modules()[name]
    numbers = {numeric.name for numeric in numeric_fields(_params_class(spec))} | (STRUCTURAL_FIELDS - {"name"})
    tree = ast.parse(textwrap.dedent(inspect.getsource(_module_class(spec))))
    direct = {
        node.attr
        for method in ast.walk(tree)
        if isinstance(method, ast.FunctionDef) and method.name != "__init__"
        for node in ast.walk(method)
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "self.params"
    }
    assert not direct & numbers


def test_debug_module_defaults_keep_working(store):
    assert DebugModule(DebugParams()).value("width") == 800


def test_a_range_is_widened_until_the_value_is_given_back(store):
    sample(glow=lambda: 1.0, cold=-2.0)
    assert store.widen("sample.cold", 5.0).max == 5.0
    store.apply({"sample.cold": 4.5})
    store.widen("sample.glow", 6)
    store.apply({"sample.glow": 5.5})
    assert store.get("sample.glow") == 5.5
    store.clear("sample.cold")
    assert ranges(store)["sample.cold"] == (-4.0, 1.0)
    for key in ("sample.flag", "sample.glow_"):
        with pytest.raises(ObliqueError):
            store.widen(key, 9)
    store.make_room({"sample.gone": 9, "sample.flag": 9, "sample.cold": float("nan")})
    assert ranges(store)["sample.flag"] == (0.0, 1.0) and ranges(store)["sample.cold"] == (-4.0, 1.0)


def test_only_a_count_that_declares_its_most_keeps_it(store):
    @dataclass
    class CountParams(BaseAVParams):
        most: ParamInt = param(3, min=1, max=8)
        free: ParamInt = 4

    class CountModule(SampleModule):
        pass

    CountModule(CountParams(width=8, height=8))
    assert store.widen("count.free", 30).max == 30
    with pytest.raises(ObliqueError) as caught:
        store.widen("count.most", 9)
    assert caught.value.code == "PARAM_OUT_OF_RANGE"


def test_a_patch_may_go_past_what_a_module_declares(store):
    sample(glow=7.5)
    assert ranges(store)["sample.glow"] == (0.0, 7.5)


def test_a_rebuild_keeps_a_range_that_was_widened():
    store = ParamStore()
    with store.rebuild():
        sample()
    store.widen("sample.glow", 20)
    store.set("sample.glow", 9.0)
    with store.rebuild():
        sample()
    assert store.get("sample.glow") == 9.0 and ranges(store)["sample.glow"] == (0.0, 20.0)
    with store.rebuild():
        sample(glow=lambda: 1.0)  # means another thing now
    assert ranges(store)["sample.glow"] == (0.0, 2.0)
