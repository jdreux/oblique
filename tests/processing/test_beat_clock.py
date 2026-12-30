"""``BeatClock``: the gear's time when there is one, else a steady tempo."""

from __future__ import annotations

import pytest

from oblique import BeatClock
from oblique.core.frame import FrameContext, GearTime, begin_frame, end_frame


@pytest.fixture
def at():
    """Reads a function in a frame at a time, with or without gear."""

    def read(fn, t: float, gear: GearTime | None = None):
        begin_frame(FrameContext(0, t, 1 / 60, 60.0, t, 0, "live", gear=gear))
        try:
            return fn()
        finally:
            end_frame()

    return read


def test_without_gear_it_counts_at_its_own_tempo(at) -> None:
    beat = BeatClock(bpm=120, beats_per_bar=4)
    assert at(lambda: (beat.beat, beat.phase, beat.bar, beat.bar_phase), 2.75) == (5.5, 0.5, 1, 0.375)
    assert at(lambda: (beat.bpm, beat.playing, beat.synced), 2.75) == (120.0, True, False)


def test_gear_takes_over(at) -> None:
    beat = BeatClock(bpm=120)
    gear = GearTime(beat=9.25, bpm=90.0, playing=True, synced=True)
    assert at(lambda: (beat.beat, beat.bar, beat.bpm, beat.synced), 0.0, gear) == (9.25, 2, 90.0, True)


def test_values_for_modules(at) -> None:
    beat = BeatClock(bpm=60)
    assert at(beat.bind("bar"), 9.0) == 2.0
    assert at(beat.over(16), 4.0) == 0.25
    pulse = beat.pulse(2, decay_s=0.5)
    assert at(pulse, 4.0) == 1.0
    assert at(pulse, 4.5) == pytest.approx(0.3679, abs=1e-3)
    assert at(pulse, 5.0) < at(pulse, 4.5)
    assert at(pulse, 0.0, GearTime(beat=4.0, bpm=60.0, playing=False, synced=True)) == 0.0
    with pytest.raises(AttributeError, match="bar_phase"):
        beat.bind("nope")


def test_a_tempo_must_be_above_zero() -> None:
    with pytest.raises(ValueError):
        BeatClock(bpm=0)
