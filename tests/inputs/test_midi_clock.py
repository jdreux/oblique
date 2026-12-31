"""Musical time from MIDI clock ticks, which a frame loop sees late and in bunches."""

from __future__ import annotations

import random

import mido
import pytest

from oblique.inputs.midi.core.midi_clock import TICKS, MidiClock

FPS = 60.0


class Gear:
    """A sequencer whose messages a :class:`MidiClock` sees once per frame, up to 1 ms late."""

    def __init__(self, bpm: float = 126.0, fps: float = FPS, name: str = "Tonverk", clock: MidiClock | None = None):
        self.bpm, self.fps, self.name = bpm, fps, name
        self.clock = MidiClock() if clock is None else clock
        self.random = random.Random(3)
        self.now = 0.0
        self.next_tick = 0.0071
        self.ticks = 0  # sent so far
        self.muted = False

    def pause(self, seconds: float) -> list:
        """Frames in which the gear sends no ticks and makes no progress, as some do while stopped."""
        seen = []
        for _ in range(round(seconds * self.fps)):
            self.now += 1.0 / self.fps
            self.clock.update([], self.now)
            seen.append(self.clock.read(self.now))
        self.next_tick = self.now + 0.0071
        return seen

    def say(self, kind: str, **values) -> None:
        self.clock.update([(self.name, mido.Message(kind, **values))], self.now)

    def beats(self) -> float:
        """Beats since the first tick, now."""
        return (self.ticks - (self.next_tick - self.now) * self.bpm * TICKS / 60) / TICKS

    def run(self, seconds: float) -> list:
        """The readings of the frames in *seconds*, each with the true number of beats."""
        seen = []
        for _ in range(round(seconds * self.fps)):
            self.now += 1.0 / self.fps + self.random.uniform(-0.002, 0.002)
            messages = []
            while self.next_tick + self.random.uniform(0.0, 0.001) <= self.now:
                messages.append((self.name, mido.Message("clock")))
                self.next_tick += 60.0 / self.bpm / TICKS
                self.ticks += 1
            self.clock.update([] if self.muted else messages, self.now)
            seen.append((self.clock.read(self.now), self.beats()))
        return seen


def errors_ms(seen: list, gear: Gear, start: float = 0.0) -> list[float]:
    return [abs(read.beat - (true - start)) * 60_000 / gear.bpm for read, true in seen]


@pytest.mark.parametrize("fps", [30.0, 60.0, 120.0])
@pytest.mark.parametrize("bpm", [60.0, 126.0, 174.0])
def test_the_beat_is_within_6_ms_and_the_tempo_within_1_bpm(bpm, fps) -> None:
    gear = Gear(bpm, fps)
    gear.say("start")
    gear.run(1.0)
    seen = gear.run(6.0)
    assert max(errors_ms(seen, gear)) < 6.0
    assert all(abs(read.bpm - bpm) < 1.0 and read.playing and read.synced for read, _ in seen)
    beats = [read.beat for read, _ in seen]
    assert beats == sorted(beats)


def test_nothing_is_said_before_the_tempo_is_known() -> None:
    gear = Gear()
    assert gear.clock.read(0.0) is None
    gear.say("start")
    assert gear.run(0.1)[-1][0] is None
    assert gear.run(0.4)[-1][0] is not None


def test_stop_holds_continue_goes_on_and_start_goes_back() -> None:
    gear = Gear()
    gear.say("start")
    gear.run(3.0)
    gear.say("stop")
    held = gear.run(1.0)
    assert not held[-1][0].playing and held[-1][0].synced
    assert held[0][0].beat == held[-1][0].beat == pytest.approx(3.0 * 126 / 60, abs=0.06)

    at = gear.beats()
    gear.say("continue")
    resumed = gear.run(1.0)[-1]
    assert resumed[0].playing
    assert resumed[0].beat == pytest.approx(held[-1][0].beat + resumed[1] - at, abs=0.06)

    first = gear.ticks / TICKS
    gear.say("start")
    seen = gear.run(1.0)
    assert seen[0][0].beat < 0.05
    assert max(errors_ms(seen, gear, first)) < 6.0


def test_a_song_position_is_where_continue_goes_on() -> None:
    gear = Gear()
    gear.say("start")
    gear.run(1.0)
    gear.say("stop")
    gear.say("songpos", pos=64)
    assert gear.run(0.1)[-1][0].beat == 16.0
    first = gear.ticks / TICKS
    gear.say("continue")
    read, true = gear.run(1.0)[-1]
    assert read.beat == pytest.approx(16.0 + true - first, abs=0.02)


@pytest.mark.parametrize("silence", [0.15, 1.0, 4.0])
def test_the_beat_does_not_jump_after_a_stop_without_ticks(silence) -> None:
    gear = Gear(120.0)
    gear.say("start")
    gear.run(2.0)
    gear.say("stop")
    held = gear.pause(silence)
    assert held[0].beat == held[-1].beat == pytest.approx(4.0, abs=0.06)

    gear.say("continue")
    waiting = gear.pause(0.1)  # the first tick takes a moment
    assert waiting[-1].playing and waiting[-1].beat == held[-1].beat
    seen = gear.run(3.0)
    assert max(errors_ms(seen, gear)) < 25.0  # a tick is 21 ms
    assert max(errors_ms(seen[60:], gear)) < 6.0


def test_a_start_after_a_stop_without_ticks_is_beat_0() -> None:
    gear = Gear(120.0)
    gear.say("start")
    gear.run(2.0)
    gear.say("stop")
    gear.pause(4.0)
    first = gear.ticks / TICKS
    gear.say("start")
    assert gear.pause(0.1)[-1].beat == 0.0
    seen = gear.run(3.0)
    assert max(errors_ms(seen, gear, first)) < 25.0
    assert max(errors_ms(seen[60:], gear, first)) < 6.0


def test_a_song_position_that_comes_first_is_where_continue_goes_on() -> None:
    gear = Gear(120.0)
    gear.say("songpos", pos=64)
    gear.say("continue")
    read, true = gear.run(1.0)[-1]
    assert read.beat == pytest.approx(16.0 + true, abs=0.02)


def test_continue_goes_back_to_a_song_position_sent_while_the_clock_ran_on() -> None:
    gear = Gear(120.0)
    gear.run(1.0)
    gear.say("songpos", pos=64)
    gear.run(2.0)
    first = gear.ticks / TICKS
    gear.say("continue")
    read, true = gear.run(1.0)[-1]
    assert read.beat == pytest.approx(16.0 + true - first, abs=0.02)


@pytest.mark.parametrize("then", ["start", "stop"])
def test_a_song_position_that_was_moved_on_from_is_forgotten(then) -> None:
    gear = Gear(120.0)
    gear.say("songpos", pos=64)
    gear.say(then)
    gear.say("continue")
    read, true = gear.run(1.0)[-1]
    assert read.beat == pytest.approx(true, abs=0.02)


def test_a_song_position_is_kept_for_the_device_that_sent_it() -> None:
    gear = Gear(120.0, name="A")
    gear.say("start")
    gear.run(1.0)
    gear.clock.update([("B", mido.Message("songpos", pos=64))], gear.now)
    gear.say("stop")
    gear.say("continue")
    read, true = gear.run(1.0)[-1]
    assert read.beat == pytest.approx(true, abs=0.05)
    gear.say("stop")
    other = Gear(120.0, name="B", clock=gear.clock)
    other.now, other.next_tick = gear.now, gear.now + 0.0071
    other.say("continue")
    read, true = other.run(1.0)[-1]
    assert gear.clock.device == "B" and read.beat == pytest.approx(16.0 + true, abs=0.02)


def test_a_clock_that_was_running_already_counts_as_playing() -> None:
    gear = Gear()
    seen = gear.run(2.0)
    assert seen[-1][0].playing
    assert max(errors_ms(seen[60:], gear)) < 6.0


def test_a_change_of_tempo_is_followed() -> None:
    gear = Gear(120.0)
    gear.say("start")
    gear.run(3.0)
    gear.bpm = 140.0
    near = gear.run(1.0)
    assert max(errors_ms(near, gear)) < 40.0
    gear.run(1.0)
    seen = gear.run(2.0)
    assert max(errors_ms(seen, gear)) < 6.0 and seen[-1][0].bpm == pytest.approx(140.0, abs=0.6)


def test_the_beat_goes_on_when_the_ticks_are_lost_and_meets_them_again() -> None:
    gear = Gear()
    gear.say("start")
    gear.run(4.0)
    gear.muted = True
    lost = gear.run(4.0)
    assert not lost[-1][0].synced and lost[-1][0].playing
    assert max(errors_ms(lost, gear)) < 15.0
    gear.muted = False
    back = gear.run(3.0)
    assert back[-1][0].synced
    assert max(errors_ms(back, gear)) < 15.0


def test_one_device_is_followed_until_it_is_silent_or_another_starts() -> None:
    clock = MidiClock()
    clock.update([("A", mido.Message("start"))], 0.0)
    clock.update([("A", mido.Message("clock"))], 0.0)
    clock.update([("B", mido.Message("start")), ("B", mido.Message("clock"))], 0.1)
    assert clock.device == "A"
    clock.update([("A", mido.Message("stop"))], 0.2)
    clock.update([("B", mido.Message("clock"))], 0.3)
    assert clock.device == "A"
    clock.update([("B", mido.Message("start")), ("B", mido.Message("clock"))], 0.4)
    assert clock.device == "B"
    clock.update([("A", mido.Message("clock"))], 3.0)
    assert clock.device == "A"
    clock.update([("C", mido.Message("stop"))], 9.0)
    assert clock.device == "A"
