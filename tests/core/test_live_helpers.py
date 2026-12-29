"""``controls()`` marks values as shown in the panel and leaves the modules alone."""

from unittest.mock import Mock

import pytest

from oblique.core import live_api
from oblique.core.live_helpers import make_controls_fn
from oblique.core.param_store import ParamStore, use_store
from oblique.modules.core.base_av_module import BaseAVParams
from oblique.modules.effects.feedback import FeedbackModule, FeedbackParams
from oblique.modules.effects.level_module import LevelModule, LevelParams
from oblique.modules.utility.debug import DebugModule, DebugParams

SIZE = {"width": 8, "height": 8}


def shown(store: ParamStore) -> dict[str, str]:
    return {entry.key: entry.group for entry in store.all_entries() if entry.shown}


@pytest.fixture
def store():
    with use_store(ParamStore()) as store:
        yield store


def test_a_bound_value_keeps_its_function(store):
    level = LevelModule(LevelParams(parent_module=DebugModule(DebugParams()), brightness=lambda: 0.7, **SIZE))

    live_api.controls(level)

    assert level.value("brightness") == 0.7
    store.set("level.brightness", 0.5)
    assert level.value("brightness") == pytest.approx(0.35)


def test_two_number_fields_get_x_and_y(store):
    feedback = FeedbackModule(FeedbackParams(input_texture=DebugModule(DebugParams()), **SIZE))

    live_api.controls(feedback)

    assert set(shown(store)) == {"feedback.feedback_strength", "feedback.direction.x", "feedback.direction.y"}


def test_group_is_the_heading_and_not_the_key(store):
    window = Mock()
    controls = make_controls_fn(store, window)
    one, two = (DebugModule(DebugParams()) for _ in range(2))

    controls(one, group="numbers")
    assert shown(store) == {"debug.number": "numbers"}
    controls(one, two, group="ignored for several")
    assert shown(store) == {"debug.number": "debug", "debug_2.number": "debug_2"}
    assert window.mark_dirty.call_count == 2


def test_a_module_built_without_a_store_is_added():
    module = DebugModule(DebugParams())
    assert module.param_entries is None
    store = ParamStore()

    make_controls_fn(store, None)(module)
    store.set("debug.number", 3.0)

    assert module.value("number") == 3.0


def test_a_module_without_numbers_can_be_shown_twice(store):
    from oblique.modules.audio_reactive.protoplasm import ProtoplasmModule, ProtoplasmParams

    module = ProtoplasmModule(ProtoplasmParams(**SIZE))
    for _ in range(2):
        live_api.controls(module)
    assert module.name == "protoplasm" and len(store) == 0


def test_controls_does_nothing_outside_a_run():
    module = DebugModule(DebugParams())
    live_api.controls(module)
    assert module.param_entries is None and isinstance(module.params, BaseAVParams)
