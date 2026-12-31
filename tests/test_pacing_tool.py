"""``tools/pacing.py``: what it says about made-up frames, and the question whether a window is covered."""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

import pytest

from oblique.core import covered
from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def tool():
    return load_module("pacing_tool", ROOT / "tools" / "pacing.py")


def _frame(tool, part="normal", interval=16.7, before=0.5, step=4.0, overslept=0.1, swap=1.0, **rest):
    values = {"gc_ms": 0.0, "reload": False, "covered": False, **rest}
    return tool.Frame(part, 0.0, interval, before, step, 10.0, overslept, swap, **values)


def test_a_late_frame_is_put_down_to_what_took_longer_than_usual(tool) -> None:
    frames = [_frame(tool) for _ in range(994)]
    frames += [
        _frame(tool, interval=33.0, swap=17.0),
        _frame(tool, interval=33.0, swap=17.0),
        _frame(tool, interval=30.0, overslept=13.0),
        _frame(tool, interval=30.0, step=25.0),
        _frame(tool, interval=60.0, before=50.0, reload=True),
        _frame(tool, interval=40.0, step=30.0, gc_ms=20.0),
    ]
    verdict = tool.summarise("normal", frames)
    assert (verdict.late, verdict.longest_ms, verdict.steady) == (6, 60.0, True)
    assert verdict.held_up_by == {
        "the swap": 2,
        "sleeping too long": 1,
        "drawing": 1,
        "a reload": 1,
        "garbage collection": 1,
    }


def test_each_part_is_compared_with_the_normal_one(tool) -> None:
    def part(name, late=0, covered=False):
        frames = [_frame(tool, name, covered=covered) for _ in range(1000 - late)]
        return tool.summarise(name, frames + [_frame(tool, name, interval=33.0, swap=17.0, covered=covered)] * late)

    lines = tool.compare([part("normal", 2), part("covered", 400, covered=True), part("map", 5)])
    assert lines == ["covered: WORSE than normal", "map: no clear difference"]
    assert "says nothing" in tool.compare([part("normal"), part("covered")])[0]
    assert tool.hidden_parts([part("normal"), part("covered", covered=True), part("map")]) == []
    assert tool.hidden_parts([part("normal", covered=True), part("map")]) == ["normal (100%)"]
    assert tool.hidden_parts([part("normal"), part("silent", covered=True)]) == ["silent (100%)"]
    assert tool.judge([part("normal"), part("covered", covered=True)], True, False)[:2] == (True, True)
    assert tool.judge([part("normal", covered=True)], True, False)[:2] == (False, False)  # steady, but unseen
    assert tool.judge([part("normal")], False, True)[:2] == (False, False)


@pytest.mark.parametrize("fault", ["locked", "off"])
def test_nothing_is_run_while_nobody_can_see_the_screen(tool, monkeypatch, capsys, fault) -> None:
    monkeypatch.setattr(tool, "screen_fault", lambda: fault)
    assert tool.main(["--patch", "no.such.patch"]) == tool.NOT_VALID
    assert f"The screen is {fault}" in capsys.readouterr().out


def test_a_run_that_starts_hidden_is_stopped(tool) -> None:
    quits = []
    show = types.SimpleNamespace(quit=lambda: quits.append(True))
    for covered_now, stopped in ((False, False), (None, False), (True, True)):
        trial = tool.Trial(show, {"normal": 60.0})
        trial._part, trial._started = "normal", time.perf_counter() - 3.5
        trial.frames = [_frame(tool, covered=covered_now)] * 60
        trial.before_frame(0.0)
        assert trial.hidden is stopped and not trial.done
    assert quits == [True]


def test_the_state_of_the_screen_is_only_known_on_macos(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert covered.screen_fault() is None

    def missing() -> str:
        raise AttributeError("no such function")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(covered, "_screen_fault", missing)
    assert covered.screen_fault() is None


def test_whether_a_window_is_covered_is_only_known_on_macos(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert covered.is_covered(object()) is None
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(covered.glfw, "get_cocoa_window", lambda window: 1, raising=False)
    for state, expected in ((0, True), (2, False), (8194, False)):
        monkeypatch.setattr(covered, "_question", lambda state=state: (lambda window, selector: state, 0))
        assert covered.is_covered(object()) is expected
