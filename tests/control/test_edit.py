"""Swapping and dropping modules of a running show, and what becomes of the changes."""

from __future__ import annotations

import pytest

from oblique.core import renderer, sketchbook
from oblique.core.edits import Edit
from oblique.core.errors import ObliqueError
from oblique.core.patch_loader import load_patch
from tests.conftest import create_gpu_context
from tests.control.test_studio import call, run

PATCH = """\
from oblique import ObliquePatch
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

def oblique_patch(width, height):
    ring = ShapesModule(ShapesParams(width=width, height=height, name="ring", radius=0.3))
    level = ring.to(LevelModule, name="level", brightness=0.1)
    end = level.finish()
    return ObliquePatch(tick_callback=lambda t: end)
"""
HELD = (
    PATCH.replace("lambda t: end", "tick")
    .replace("    return", "    def tick(t):\n        end.params.input_texture = level\n        return end\n    return")
    .replace("level.finish()", "ring.to(LevelModule, name='end')")
    .replace("input_texture", "parent_module")
)


@pytest.fixture
def patch(tmp_path):
    create_gpu_context().release()
    renderer.cleanup_shader_cache()
    file = tmp_path / "patch.py"
    file.write_text(PATCH)
    yield file
    renderer.cleanup_shader_cache()


def shown(show) -> dict[str, str]:
    return {module.name: type(module).__name__ for module in show.reloader.patch.modules}


def edits(show) -> dict:
    return show.server.status["edits"]


def reload(show):
    call(show, "reload")
    yield
    yield


def test_changes_are_made_undone_and_made_again(patch) -> None:
    def script(show):
        yield
        code = shown(show)
        call(show, "params.set", key="level.brightness", value=0.4)
        told = call(show, "edit.swap", module="ring", to="CalabiYau")
        assert (told["undo"], told["redo"], told["changes"][0]["was"]) == (1, 0, "ShapesModule")
        yield
        call(show, "edit.drop", module="level")
        yield
        assert "level" not in shown(show) and shown(show)["ring"] == "CalabiYau"
        assert show.runner.last.error is None
        call(show, "edit.undo")
        assert show.store.get("level.brightness") == 0.4  # it was gone with the module
        call(show, "edit.undo")
        yield
        assert shown(show) == code and edits(show)["changes"] == []
        assert call(show, "edit.redo")["redo"] == 1 and shown(show)["ring"] == "CalabiYau"
        call(show, "edit.discard")
        assert shown(show) == code and patch.read_text() == PATCH
        with pytest.raises(ObliqueError, match="no module 'nobody'"):
            call(show, "edit.drop", module="nobody")
        with pytest.raises(ObliqueError, match="Nothing would be left"):
            call(show, "edit.drop", module="ring")
        with pytest.raises(ObliqueError, match="does not fit"):
            call(show, "edit.swap", module="ring", to="BlurModule")
        assert shown(show) == code

    run(patch, script)


def test_what_the_patch_wires_in_its_tick_stays(patch) -> None:
    patch.write_text(HELD)

    def script(show):
        yield
        with pytest.raises(ObliqueError, match="own code puts 'level'"):
            call(show, "edit.drop", module="level")
        assert "level" in shown(show) and edits(show)["changes"] == []

    run(patch, script)


def test_a_change_goes_once_the_code_has_it_and_is_told_if_it_no_longer_fits(patch) -> None:
    def script(show):
        yield
        call(show, "edit.swap", module="ring", to="CalabiYau")
        call(show, "edit.drop", module="level")
        call(show, "edit.hand")
        yield
        entry = call(show, "journal.list")[-1]
        assert (entry["kind"], entry["by"], [edit["module"] for edit in entry["edits"]]) == (
            "edits",
            "artist",
            ["ring", "level"],
        )
        patch.write_text(PATCH.replace("level.finish()", "ring.finish()").replace("    level = ", "    # "))
        yield from reload(show)
        assert [change["module"] for change in edits(show)["changes"]] == ["ring"]
        written = patch.read_text().replace("ShapesModule(ShapesParams(", "CalabiYau(CalabiYauParams(")
        written = written.replace("radius=0.3", "").replace(
            "generative.shapes import ShapesModule, ShapesParams",
            "generative.calabi_yau import CalabiYau, CalabiYauParams",
        )
        patch.write_text(written)
        yield from reload(show)
        assert edits(show) == {
            "changes": [],
            "undo": 0,
            "redo": 0,
            "waiting": 0,
            "handed": False,
            "unsaved": None,
            "state": False,
        }
        assert sketchbook.read_edits(patch) == ([], False)

        call(show, "edit.swap", module="ring", to="FieldModule")
        patch.write_text(patch.read_text().replace('"ring"', '"circle"'))
        yield from reload(show)
        [change] = edits(show)["changes"]
        assert "no module called 'ring'" in change["problem"] and show.runner.last.error is None

    run(patch, script)


def test_a_show_starts_from_the_code_and_offers_what_was_left(patch) -> None:
    def first(show):
        yield
        call(show, "edit.swap", module="ring", to="CalabiYau")

    def second(show):
        yield
        assert shown(show)["ring"] == "ShapesModule" and edits(show)["waiting"] == 1
        call(show, "edit.resume")
        assert shown(show)["ring"] == "CalabiYau" and edits(show)["waiting"] == 0
        call(show, "edit.discard")

    def third(show):
        yield
        assert edits(show)["waiting"] == 0

    for script in (first, second, third):
        run(patch, script)


def test_a_take_has_the_changes(patch) -> None:
    def script(show):
        yield
        call(show, "take.save", note="code")
        call(show, "edit.swap", module="ring", to="CalabiYau")
        yield
        call(show, "take.save", note="swapped")
        call(show, "take.go", number=1)
        yield
        yield
        assert shown(show)["ring"] == "ShapesModule" and edits(show)["changes"] == []
        assert call(show, "take.go", number=2)["saved"] is None
        yield
        yield
        assert shown(show)["ring"] == "CalabiYau" and show.server.status["take"] == {"number": 2, "changed": False}

    run(patch, script)
    assert sketchbook.find_take(patch, 2).edits == [Edit("ring", "CalabiYau")]
    with sketchbook.opened(f"take:2:{patch}") as (ref, _):
        assert "CalabiYau" in [type(module).__name__ for module in load_patch(ref, 32, 18).modules]
    assert "CalabiYau" not in [type(module).__name__ for module in load_patch(str(patch), 32, 18).modules]


def test_the_choices_are_drawn_beside_the_patch_without_touching_it(patch) -> None:
    from oblique.core.live_path import LivePath

    def script(show):
        yield
        path = LivePath(show.runner.ctx, renderer.target_pool())
        show.runner.observer = path.frame
        yield
        keys, steps = list(show.store._entries), [step.name for step in path.steps]
        names = [choice["name"] for choice in call(show, "edit.choices", module="level")["choices"]]
        assert "BlurModule" in names and list(show.store._entries) == keys
        path.offer(show.previews)
        path.collect()
        for _ in names:
            yield
            frame = path.collect()
        sheet, pixels = frame.sheets["choices"]
        assert len(sheet.cells) == len(names) and any(pixels[::4])
        assert [step.name for step in path.steps] == steps and show.runner.last.error is None
        call(show, "edit.choices")
        path.offer(show.previews)
        yield
        assert "choices" not in path.collect().sheets
        show.runner.observer = None
        path.release()

    run(patch, script)


def test_a_change_that_cannot_be_saved_is_shown_told_and_undone(patch) -> None:
    folder = sketchbook.sketchbook_folder(patch)

    def script(show):
        yield
        code = shown(show)
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.write_text("in the way")
        told = call(show, "edit.swap", module="ring", to="CalabiYau")
        assert shown(show)["ring"] == "CalabiYau" and told["undo"] == 1
        assert "edits.json" in told["unsaved"]
        with pytest.raises(ObliqueError, match="edits.json"):
            call(show, "edit.keep")
        assert call(show, "edit.undo")["redo"] == 1 and shown(show) == code
        call(show, "edit.redo")
        assert call(show, "edit.discard")["unsaved"] and shown(show) == code
        call(show, "edit.undo")
        yield
        assert show.runner.last.error is None
        folder.unlink()
        assert call(show, "edit.keep")["unsaved"] is None
        assert sketchbook.read_edits(patch) == ([Edit("ring", "CalabiYau")], False)

    run(patch, script)


def test_a_change_is_saved_as_the_show_ends_if_that_failed_before(patch) -> None:
    folder = sketchbook.sketchbook_folder(patch)

    def script(show):
        yield
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.write_text("in the way")
        call(show, "edit.drop", module="level")
        folder.unlink()

    run(patch, script)
    assert sketchbook.read_edits(patch) == ([Edit("level")], False)


def test_changes_of_last_time_that_cannot_be_discarded_stay_on_offer(patch, monkeypatch) -> None:
    sketchbook.write_edits(patch, [Edit("level")])

    def refuse(*_):
        raise ObliqueError("IO_ERROR", "Cannot write.")

    def script(show):
        yield
        with monkeypatch.context() as broken:
            broken.setattr(sketchbook, "write_edits", refuse)
            with pytest.raises(ObliqueError, match="Cannot write"):
                call(show, "edit.discard")
        assert edits(show)["waiting"] == 1
        assert call(show, "edit.discard")["waiting"] == 0

    run(patch, script)
    assert sketchbook.read_edits(patch) == ([], False)


def test_a_saved_state_is_gone_back_to_as_often_as_wanted(patch) -> None:
    def values(show):
        return sketchbook.set_values(show.store)

    def script(show):
        yield
        code = shown(show)
        with pytest.raises(ObliqueError, match="No state is saved"):
            call(show, "edit.reload_state")
        call(show, "edit.swap", module="ring", to="CalabiYau")
        call(show, "params.set", key="level.brightness", value=0.4)
        assert call(show, "edit.save_state")["state"]
        saved, kept = shown(show), values(show)

        call(show, "params.set", key="level.brightness", value=0.2)
        call(show, "params.set", key="level.contrast", value=1.5)
        loaded = show.reloader.patch
        assert call(show, "edit.reload_state")["undo"] == 2
        assert values(show) == kept and show.reloader.patch is loaded  # nothing was built again

        for _ in range(2):
            call(show, "edit.drop", module="level")
            call(show, "edit.swap", module="ring", to="FieldModule")
            yield
            call(show, "edit.reload_state")
            yield
            assert shown(show) == saved and values(show) == kept
        assert sketchbook.read_edits(patch) == ([Edit("ring", "CalabiYau")], False)
        steps = edits(show)["undo"]
        assert call(show, "edit.reload_state")["undo"] == steps  # it is there already

        call(show, "params.set", key="level.contrast", value=1.5)
        call(show, "edit.discard")
        call(show, "params.set", key="level.brightness", value=0.1)
        lost = values(show)
        call(show, "edit.reload_state")
        call(show, "edit.undo")
        assert shown(show) == code and values(show) == lost  # a reload by mistake loses nothing
        call(show, "edit.redo")
        yield
        assert shown(show) == saved and values(show) == kept and show.runner.last.error is None

    run(patch, script)


def test_a_saved_state_keeps_a_value_past_its_range(patch) -> None:
    def script(show):
        yield
        far = show.store.entry("level.brightness").max + 3
        call(show, "params.widen", key="level.brightness", to=far)
        call(show, "params.set", key="level.brightness", value=far)
        call(show, "edit.save_state")
        call(show, "params.reset", keys=["level.brightness"])
        call(show, "edit.reload_state")
        assert show.store.get("level.brightness") == far

    run(patch, script)


def test_going_back_stops_what_is_on_its_way(patch) -> None:
    def script(show):
        yield
        call(show, "edit.save_state")
        call(show, "params.set", key="level.brightness", value=0.9, ramp_s=0.2)
        call(show, "edit.reload_state")
        for _ in range(20):
            yield
        assert sketchbook.set_values(show.store) == {}

    run(patch, script)


def test_a_saved_state_goes_with_the_code_and_the_show(patch) -> None:
    def first(show):
        yield
        call(show, "edit.save_state")
        yield from reload(show)
        assert edits(show)["state"]  # the same code again
        patch.write_text(PATCH.replace("0.3", "0.35"))
        yield from reload(show)
        assert not edits(show)["state"]
        call(show, "edit.save_state")

    def second(show):
        yield
        assert not edits(show)["state"]

    run(patch, first)
    run(patch, second)
