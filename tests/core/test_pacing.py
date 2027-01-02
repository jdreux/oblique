"""The limiter, the interval figures and the audio clock, all on a fake time source."""

import ast
import random
from pathlib import Path

import numpy as np
import pytest

from oblique.core import playback
from oblique.core.pacing import FrameIntervals, FrameLimiter, is_steady, rate_and_p99
from oblique.core.playback import AudioPlayback
from oblique.core.runner import AudioClock

ROOT = Path(__file__).resolve().parents[2]
REFRESH = 1 / 60
CHUNK = 1024
RATE = 44100


class Time:
    """A clock that moves when told to, and a little on each reading so that a spin ends."""

    def __init__(self) -> None:
        self.at = 100.0
        self.slept: list[float] = []

    def now(self) -> float:
        self.at += 1e-5
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += seconds


def _covered(time: Time, noise: random.Random) -> None:
    """A covered window's swap on macOS (GLFW 3.4, ``swapBuffersNSGL``): a sleep to the next 1/60 s, and too long."""
    time.at = (time.at // REFRESH + 1) * REFRESH + noise.uniform(0.001, 0.0035)


def _swap_times(fps: float, vsync: bool, *, blocking: bool = False, draw: float = 0.003, frames: int = 300, refresh=0):
    """When the frames of a loop went out. A *blocking* swap returns at the next refresh."""
    time = Time()
    limiter = FrameLimiter(fps, vsync, now=time.now, sleep=time.sleep, refresh=refresh)
    swaps = []

    def swap() -> None:
        if blocking:
            time.at = (time.at // REFRESH + 1) * REFRESH
        swaps.append(time.at)

    for _ in range(frames):
        time.at += draw
        limiter.present(swap)
    return np.array(swaps), time


def test_without_vsync_frames_go_out_exactly_at_the_frame_rate() -> None:
    swaps, time = _swap_times(50, vsync=False)
    assert np.allclose(np.diff(swaps), 0.02, atol=5e-5)
    # It sleeps to 2 ms short of the deadline and spins from there.
    assert np.allclose(time.slept, 0.02 - 0.003 - 0.002, atol=1e-4)


@pytest.mark.parametrize("fps, refreshes", [(60, 1), (30, 2), (90, 1)])
def test_with_vsync_the_display_paces_the_loop_at_the_rate_asked_for(fps: int, refreshes: int) -> None:
    swaps, _ = _swap_times(fps, vsync=True, blocking=True)
    assert np.allclose(np.diff(swaps), refreshes * REFRESH, atol=1e-6)


def test_with_vsync_a_slow_frame_is_not_held_back() -> None:
    swaps, time = _swap_times(60, vsync=True, blocking=True, draw=0.016)
    assert np.allclose(np.diff(swaps), REFRESH, atol=1e-6)
    assert time.slept == []


@pytest.mark.parametrize("fps", [30, 60])
def test_a_swap_that_does_not_block_leaves_the_loop_bounded(fps: int) -> None:
    swaps, _ = _swap_times(fps, vsync=True)
    assert np.allclose(np.diff(swaps), 0.9 / fps, atol=5e-5)


@pytest.mark.parametrize(
    "fps, refresh, share", [(60, 120, 1.0), (30, 120, 1.0), (60, 60, 0.9), (30, 60, 0.9), (120, 120, 0.9)]
)
def test_with_vsync_only_a_faster_display_is_paced_by_the_schedule(fps: int, refresh: int, share: float) -> None:
    swaps, _ = _swap_times(fps, vsync=True, refresh=refresh)
    assert np.allclose(np.diff(swaps), share / fps, atol=5e-5)


@pytest.mark.parametrize("refresh", [60, 120])
@pytest.mark.parametrize("fps", [30, 60])
def test_a_covered_window_keeps_the_frame_rate(fps: int, refresh: int) -> None:
    time, noise, swaps = Time(), random.Random(3), []
    limiter = FrameLimiter(fps, True, now=time.now, sleep=time.sleep, refresh=refresh)

    def swap() -> None:
        _covered(time, noise)
        swaps.append(time.at)

    for _ in range(600):
        time.at += noise.uniform(0.003, 0.0055)
        limiter.present(swap)
    rate, p99 = rate_and_p99(np.diff(swaps[60:]).tolist())
    assert is_steady(rate, p99, fps)


def test_once_it_has_left_more_room_the_limiter_still_bounds_swaps_that_stop_blocking() -> None:
    time, noise, swaps = Time(), random.Random(3), []
    limiter = FrameLimiter(60, True, now=time.now, sleep=time.sleep, refresh=60)
    for frame in range(400):
        time.at += 0.004
        limiter.present(lambda: _covered(time, noise) if frame < 200 else swaps.append(time.at))
    assert np.allclose(np.diff(swaps[5:]), 0.9 / 60, atol=5e-5)


def test_the_limiter_says_where_the_time_went() -> None:
    time = Time()
    limiter = FrameLimiter(50, False, now=time.now, sleep=lambda seconds: time.sleep(seconds + 0.004))
    for _ in range(2):
        time.at += 0.005
        limiter.present(lambda: time.sleep(0.001))
    spent = limiter.waited, limiter.overslept, limiter.swapped
    assert spent == pytest.approx((0.014, 0.002, 0.001), abs=1e-4)


def test_a_late_frame_is_not_followed_by_a_burst() -> None:
    time = Time()
    limiter = FrameLimiter(50, False, now=time.now, sleep=time.sleep)
    swaps = []
    for draw in (0.0, 0.1, 0.0, 0.0):
        time.at += draw
        limiter.present(lambda: swaps.append(time.at))
    assert np.allclose(np.diff(swaps), [0.1, 0.02, 0.02], atol=5e-5)


def test_frame_intervals_give_percentiles_of_the_last_600_and_count_the_drops() -> None:
    intervals = FrameIntervals(0.01)
    assert intervals.percentiles_ms() == (0.0, 0.0)
    at = 0.0
    intervals.presented(at)
    # 100 long ones that leave the window, then 593 on time and 7 at 1.4 or 1.6 periods.
    for length in [0.05] * 100 + [0.01] * 593 + [0.014] * 3 + [0.016] * 4:
        at += length
        intervals.presented(at)
    assert intervals.percentiles_ms() == pytest.approx((10.0, 14.0))
    assert (intervals.count, intervals.dropped) == (700, 104)
    assert intervals.last == pytest.approx(0.016)
    assert intervals.summary() == "Frame pacing: 700 intervals, p50 10.00 ms, p99 14.00 ms, 104 dropped"


# -- audio clock ---------------------------------------------------------------


class Card:
    """
    A sound card whose crystal runs 200 ppm fast, played to in real time by an :class:`AudioPlayback`.

    ``write`` returns up to 2 ms late. Frames are drawn at 60 a second while it blocks.
    """

    rate = 1.0002
    opens_after = 0.3
    latency = 0.0

    def __init__(self, time: list[float], chunks: int, stall_at: int = -1) -> None:
        self.time = time
        self.chunks = chunks
        self.stall_at = stall_at
        self.written = 0
        self.fails = False
        self.clock: AudioClock
        self.frames: list[tuple[float, float, float, int]] = []  # now, t, dt, chunks out
        self.next_frame = time[0]
        self.opened = time[0] + self.opens_after
        self.noise = random.Random(3)

    def draw_until(self, moment: float) -> None:
        while self.next_frame < moment:
            self.time[0] = self.next_frame
            self.frames.append((self.next_frame, *self.clock.next(), self.written))
            self.next_frame += 1 / 60
        self.time[0] = moment

    def __call__(self, **stream_settings):
        if self.fails:
            raise OSError("no sound card")
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def write(self, chunk) -> None:
        if self.written == self.stall_at:
            self.opened += 2.0
        done = self.opened + (self.written + 1) * CHUNK / RATE / self.rate + self.noise.uniform(0, 0.002)
        self.draw_until(done)
        self.written += 1


class Input:
    sample_rate = RATE
    num_channels = 1
    chunk_size = CHUNK
    device_name = "test"

    def __init__(self, card: Card) -> None:
        self.card = card

    def read(self):
        return np.zeros((CHUNK if self.card.written < self.card.chunks else 0, 1), np.float32)


def _play(monkeypatch, seconds: float, **card_settings) -> Card:
    """Play *seconds* of audio through a fake card, drawing frames all along, and return the card."""
    time = [50.0]
    card = Card(time, chunks=int(seconds * RATE / CHUNK), **card_settings)
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    player = AudioPlayback(Input(card), now=lambda: time[0])
    card.clock = AudioClock(player.position, 60, now=lambda: time[0])
    player._run()  # on this thread, with the card drawing the frames
    return card


def test_the_audio_clock_stays_on_the_audio_position_for_10_minutes(monkeypatch) -> None:
    card = _play(monkeypatch, 600)
    now, t, dt, _ = (np.array(column) for column in zip(*card.frames))
    # The card's own position, one chunk behind, so that the audio is there to be read.
    heard = np.maximum((now - card.opened) * card.rate - CHUNK / RATE, 0.0)

    assert t[-1] > 599.9
    assert np.abs(t - heard).max() < 0.005
    assert np.diff(t).min() >= 0.0 and dt.max() <= 0.1
    assert t[0] == 0.0 and t[now < card.opened].max() == 0.0  # held until there is sound
    # The wall clock alone would have drifted far further.
    assert abs((now[-1] - card.opened) - t[-1]) > 0.08


def test_when_the_file_ends_time_goes_on_from_where_it_was(monkeypatch) -> None:
    card = _play(monkeypatch, 5)
    last_playing = card.frames[-1][1]
    card.draw_until(card.time[0] + 3)
    t = np.array([frame[1] for frame in card.frames])

    assert t[-1] == pytest.approx(last_playing + 3, abs=0.04)
    assert np.diff(t[-200:]) == pytest.approx(1 / 60, abs=0.005)


def test_a_stall_holds_the_audio_clock_and_it_never_passes_what_was_handed_out(monkeypatch) -> None:
    card = _play(monkeypatch, 5, stall_at=100)
    _, t, dt, written = (np.array(column) for column in zip(*card.frames))

    assert np.all(t <= written * CHUNK / RATE + 1e-9)
    assert np.diff(t).min() >= 0.0 and dt.max() <= 0.1
    assert (dt[written == 100] == 0.0).sum() > 100  # about 2 s of frames that stand still


def test_without_a_sound_card_time_is_real_time(monkeypatch) -> None:
    time = [50.0]
    card = Card(time, chunks=10)
    card.fails = True
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    player = AudioPlayback(Input(card), now=lambda: time[0])
    card.clock = AudioClock(player.position, 60, now=lambda: time[0])
    player.start()
    player.join()

    card.draw_until(52.0)
    assert [frame[1] for frame in card.frames] == pytest.approx([i / 60 for i in range(len(card.frames))])
    card.draw_until(52.0 + 1.0)
    card.next_frame = 60.0  # the loop was held up
    card.draw_until(60.01)
    assert card.frames[-1][2] == 0.1


def test_playback_gives_up_on_a_card_that_takes_nothing(monkeypatch) -> None:
    time = [0.0]
    card = Card(time, chunks=1000)
    tries = []

    def refuse(chunk) -> None:
        tries.append(chunk)
        raise OSError("device unplugged")

    card.write = refuse
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    player = AudioPlayback(Input(card), now=lambda: time[0])
    player._run()

    assert len(tries) == 10 and player.position() is None


def test_playback_tells_the_input_of_each_chunk_once_it_is_out(monkeypatch) -> None:
    events = []
    card = Card([0.0], chunks=1)
    card.write = lambda chunk: events.append("write")
    monkeypatch.setattr(playback.sd, "OutputStream", card)

    class Timed(Input):
        chunks = [np.ones((1, 1), np.float32), np.zeros((0, 1), np.float32)]

        def read(self):
            raise AssertionError("playback must use next_chunk")

        def next_chunk(self):
            return self.chunks.pop(0)

        def played(self, chunk):
            events.append("played")

    AudioPlayback(Timed(card))._run()
    assert events == ["write", "played"]


# -- the render thread ---------------------------------------------------------


@pytest.mark.parametrize("module", ["oblique/core/runner.py", "oblique/core/oblique_engine.py"])
def test_the_loop_neither_sleeps_nor_reads_the_wall_clock(module: str) -> None:
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
    used = {
        f"{node.value.id}.{node.attr}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
    }
    imported = {
        f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    assert not {"time.sleep", "time.time"} & (used | imported)
