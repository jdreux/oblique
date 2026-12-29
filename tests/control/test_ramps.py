"""Values that move over time."""

from __future__ import annotations

import pytest

from oblique.control.ramps import Ramps
from oblique.core.errors import ObliqueError
from oblique.core.param_store import ParamEntry, ParamStore


@pytest.fixture
def store() -> ParamStore:
    store = ParamStore()
    store.register("a", max=10.0)
    store.register("b", max=10.0)
    for key, kind in (("m.count", "int"), ("m.on", "bool")):
        store._entries[key] = ParamEntry(key, "m", key[2:], 0.0, 0.0, 8.0 if kind == "int" else 1.0, kind)
    return store


def test_values_move_linearly_and_whole_numbers_switch_halfway(store) -> None:
    ramps = Ramps(store)
    ramps.start({"default.a": 4.0, "m.count": 6.0, "m.on": 1.0}, 2.0)

    ramps.advance(0.9)
    assert [store.get(key) for key in ("default.a", "m.count", "m.on")] == [pytest.approx(1.8), 0.0, 0.0]
    ramps.advance(0.1)
    assert [store.get(key) for key in ("default.a", "m.count", "m.on")] == [pytest.approx(2.0), 6.0, 1.0]
    ramps.advance(5.0)
    assert store.get("default.a") == 4.0
    assert len(ramps) == 0


def test_setting_a_value_ends_its_ramp_only(store) -> None:
    ramps = Ramps(store)
    ramps.start({"default.a": 4.0, "default.b": 4.0}, 1.0)
    ramps.advance(0.5)
    store.set("default.a", 9.0)
    ramps.advance(0.5)
    assert (store.get("default.a"), store.get("default.b")) == (9.0, 4.0)


def test_a_new_ramp_starts_from_where_the_value_is(store) -> None:
    ramps = Ramps(store)
    ramps.start({"default.a": 4.0}, 1.0)
    ramps.advance(0.5)
    ramps.start({"default.a": 0.0}, 1.0)
    ramps.advance(0.5)
    assert store.get("default.a") == pytest.approx(1.0)


def test_no_time_sets_at_once_and_a_value_that_goes_is_dropped(store) -> None:
    ramps = Ramps(store)
    ramps.start({"default.a": 3.0}, 0.0)
    assert store.get("default.a") == 3.0
    ramps.start({"default.b": 3.0}, 1.0)
    del store._entries["default.b"]
    ramps.advance(0.5)
    assert len(ramps) == 0
    with pytest.raises(ObliqueError):
        ramps.start({"default.b": 3.0}, 1.0)
