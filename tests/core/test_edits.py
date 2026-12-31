"""Swapping and dropping modules of a patch that its code has built."""

from __future__ import annotations

import pytest

from oblique import AudioFileInput, ObliquePatch
from oblique.core.building import recording
from oblique.core.edits import Edit, apply_edits, build_swap, swaps_for, wired, with_edit
from oblique.core.param_store import ParamStore
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

SIZE = {"width": 64, "height": 36}


def build(scenes: bool = False):
    """ring -> level -> displace (by map) -> mix with other -> bloom -> grade."""
    ring = ShapesModule(ShapesParams(**SIZE, name="ring", radius=lambda: 0.2, count=3))
    other = ShapesModule(ShapesParams(**SIZE, name="other"))
    map_ = ShapesModule(ShapesParams(**SIZE, name="map"))
    level = ring.to(LevelModule, name="level", brightness=0.2)
    bent = level.to(DisplaceModule, name="bent", map_texture=map_)
    mix = bent.mix(other, name="mix")
    end = mix.finish()
    modules = [ring, other, map_, level, bent, mix, wired(end)[0][1], end]
    if scenes:
        return ObliquePatch(scenes={"all": end, "alone": other}), modules
    return ObliquePatch(tick_callback=lambda t: end), modules


def edited(*edits: Edit, scenes: bool = False):
    with recording() as built:
        patch, _ = build(scenes)
        modules = built.modules
        outcomes, gone = apply_edits(patch, modules, edits)
    return patch, {module.name: module for module in modules}, outcomes, {module.name for module in gone}


def feeds(module) -> list[str]:
    return [source.name for _, source in wired(module)]


def test_a_dropped_module_is_replaced_by_its_main_input() -> None:
    patch, named, [outcome], gone = edited(Edit("level"))
    assert feeds(named["bent"]) == ["ring", "map"]
    assert (outcome.was, outcome.also, outcome.problem, gone) == ("LevelModule", [], None, {"level"})
    _, named, _, _ = edited(Edit("mix"))
    assert feeds(named["bloom"]) == ["bent"]


def test_what_has_nothing_to_work_on_goes_with_its_source() -> None:
    _, named, [outcome], gone = edited(Edit("ring"))
    assert gone == {"ring", "level", "bent"} and outcome.also == ["level", "bent"]
    assert feeds(named["mix"]) == ["map", "other"]


def test_an_input_that_may_be_empty_is_left_empty() -> None:
    _, named, [outcome], _ = edited(Edit("map"))
    assert feeds(named["bent"]) == ["level"] and outcome.also == []


def test_what_cannot_be_dropped_says_why_and_changes_nothing() -> None:
    patch, named, [grade, missing], gone = edited(Edit("grade"), Edit("nobody"))
    assert "finished picture" in grade.problem and "no module called 'nobody'" in missing.problem
    assert not gone and feeds(named["grade"]) == ["bloom"] and patch.tick(0.0) is named["grade"]
    _, named, [outcome], gone = edited(Edit("other"), scenes=True)
    assert "scene 'alone'" in outcome.problem and not gone and feeds(named["mix"]) == ["bent", "other"]


def test_a_swapped_module_keeps_its_place_its_name_and_the_values_that_mean_the_same() -> None:
    store = ParamStore()
    with store.rebuild():
        patch, named, [ring, level], _ = edited(Edit("ring", "FieldModule"), Edit("level", "BlurModule"))
    assert type(named["ring"]).__name__ == "FieldModule"
    assert isinstance(named["level"], BlurModule) and feeds(named["level"]) == ["ring"]
    assert feeds(named["bent"]) == ["level", "map"]
    assert set(ring.lost) == {"radius", "count"} and level.lost == ["brightness"]
    assert "level.blur_amount" in store and "level.brightness" not in store


def test_the_last_module_can_be_swapped_and_the_tick_follows() -> None:
    patch, named, outcomes, _ = edited(Edit("grade", "PolkaDotsModule"), Edit("bloom"))
    assert [outcome.problem for outcome in outcomes] == [None, None]
    assert patch.tick(0.0) is named["grade"] and feeds(named["grade"]) == ["mix"]


def test_a_swap_that_the_code_has_is_done() -> None:
    _, _, [outcome], gone = edited(Edit("level", "LevelModule"))
    assert outcome.done and not gone


@pytest.mark.parametrize(
    ("name", "fits", "not_"), [("ring", "CalabiYau", "BlurModule"), ("level", "BlurModule", "CalabiYau")]
)
def test_what_fits(name, fits, not_) -> None:
    _, modules = build()
    module = next(module for module in modules if module.name == name)
    names = [spec.name for spec in swaps_for(module)]
    assert fits in names and not_ not in names and type(module).__name__ not in names


def test_every_choice_can_be_built() -> None:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    _, modules = build()
    for module in modules:
        for spec in swaps_for(module):
            new = build_swap(module, spec, audio)
            assert new.name == module.name and len(wired(new)) == len(wired(module))


def test_a_second_change_of_a_module_replaces_the_first() -> None:
    assert with_edit([Edit("a", "B"), Edit("c")], Edit("a")) == [Edit("c"), Edit("a")]
