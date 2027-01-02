"""Ending work that takes too long, from another thread."""

import threading
import time

import pytest

from oblique.core.errors import ObliqueError
from oblique.toolkit import time_limit
from oblique.toolkit.time_limit import TimeLimit


def test_the_result_comes_back_and_nothing_is_left():
    assert TimeLimit(60).run(lambda: 7) == 7
    with pytest.raises(ZeroDivisionError):
        TimeLimit(60).run(lambda: 1 / 0)
    time.sleep(0.2)
    assert "time-limit" not in {thread.name for thread in threading.enumerate()}


def endless(cleaned: list | None = None) -> None:
    try:
        while True:
            try:
                time.sleep(0.001)
            except Exception:  # as a careless patch has
                pass
    finally:
        if cleaned is not None:
            cleaned.append(True)


def test_a_loop_is_ended_and_cleans_up():
    cleaned = []
    with pytest.raises(ObliqueError) as caught:
        TimeLimit(0.05).run(lambda: endless(cleaned))
    assert caught.value.code == "TIME_LIMIT" and cleaned == [True]


def test_an_interrupt_that_is_swallowed_is_repeated(monkeypatch):
    monkeypatch.setattr(time_limit, "AGAIN_SECONDS", 0.05)

    def stubborn() -> None:
        for _ in range(2):
            try:
                endless()
            except BaseException:  # noqa: BLE001
                pass
        endless()

    with pytest.raises(ObliqueError, match="ended"):
        TimeLimit(0.05).run(stubborn)


def test_interrupt_ends_it_at_once():
    limit = TimeLimit(60)
    threading.Timer(0.05, limit.interrupt).start()
    began = time.monotonic()
    with pytest.raises(ObliqueError):
        limit.run(endless)
    assert time.monotonic() - began < 5


def test_an_interrupt_never_strikes_after_the_work():
    """Work that ends at about the same moment as its time: a result or the error, and nothing later."""
    outcomes = set()
    for index in range(400):
        limit = TimeLimit(0.001)
        try:
            outcomes.add(limit.run(lambda: time.sleep(0.0008 + index % 5 * 0.0001) or "done"))
        except ObliqueError:
            outcomes.add("ended")
        for _ in range(200):  # where a late one would come out
            pass
    assert outcomes <= {"done", "ended"}
