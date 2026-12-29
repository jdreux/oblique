"""Choosing a display by index or name."""

import pytest

from oblique.core.errors import ExitCode, ObliqueError
from oblique.core.monitors import pick_monitor

MONITORS = ["Built-in Retina Display", "EPSON PJ", "DELL U2720Q"]


@pytest.mark.parametrize(("wanted", "index"), [(None, 0), (0, 0), (2, 2), ("1", 1), (" 2 ", 2)])
def test_by_index(wanted, index) -> None:
    assert pick_monitor(MONITORS, wanted) == index


@pytest.mark.parametrize(("wanted", "index"), [("epson", 1), ("U27", 2), ("retina", 0), ("dis", 0)])
def test_by_part_of_a_name(wanted, index) -> None:
    assert pick_monitor(MONITORS, wanted) == index


def test_a_whole_name_wins_over_part_of_another() -> None:
    assert pick_monitor(["HDMI 2", "HDMI"], "hdmi") == 1


@pytest.mark.parametrize("wanted", ["benq", 3, "3", "-1", ""])
def test_no_match_lists_the_names(wanted) -> None:
    with pytest.raises(ObliqueError) as caught:
        pick_monitor(MONITORS, wanted)
    assert caught.value.code == "USAGE_ERROR" and caught.value.exit_code == ExitCode.USAGE
    for index, name in enumerate(MONITORS):
        assert f"{index}: {name}" in caught.value.message


def test_a_single_monitor() -> None:
    assert [pick_monitor(["screen"], wanted) for wanted in (None, 0, "scr")] == [0, 0, 0]
    with pytest.raises(ObliqueError, match="0: screen"):
        pick_monitor(["screen"], 1)


def test_no_monitor() -> None:
    with pytest.raises(ObliqueError, match="none"):
        pick_monitor([], None)
