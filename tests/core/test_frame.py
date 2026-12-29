"""The frame context, and once-per-frame operators."""

from collections.abc import Iterator
from dataclasses import replace

import pytest

from oblique.core import frame
from oblique.processing.base_processing_operator import BaseProcessingOperator

CTX = frame.FrameContext(index=0, t=1.0, dt=0.1, fps=10.0, audio_time=1.0, seed=7, mode="offline")


@pytest.fixture(autouse=True)
def close_frame() -> Iterator[None]:
    yield
    if frame.frame_serial() is not None:
        frame.end_frame()


class Counter(BaseProcessingOperator[int]):
    def __init__(self) -> None:  # no super().__init__(), like FFTBands
        self.frames: list[frame.FrameContext] = []

    def compute(self, frame: frame.FrameContext) -> int:
        self.frames.append(frame)
        return len(self.frames)


def test_current_frame_is_only_there_inside_a_frame() -> None:
    with pytest.raises(RuntimeError):
        frame.current_frame()
    frame.begin_frame(CTX)
    assert frame.current_frame() is CTX
    frame.end_frame()
    with pytest.raises(RuntimeError):
        frame.current_frame()


def test_frames_do_not_nest() -> None:
    frame.begin_frame(CTX)
    with pytest.raises(RuntimeError, match="Frame 0 is still open"):
        frame.begin_frame(replace(CTX, index=1))
    assert frame.current_frame() is CTX

    frame.end_frame()
    with pytest.raises(RuntimeError):
        frame.end_frame()


def test_work_put_off_runs_once_after_the_frame_closed() -> None:
    seen = []
    with pytest.raises(RuntimeError):
        frame.run_at_frame_end(lambda: None)
    frame.begin_frame(CTX)
    frame.run_at_frame_end(lambda: seen.append(frame.frame_serial()))
    assert seen == []
    frame.end_frame()
    assert seen == [None]
    frame.begin_frame(CTX)
    frame.end_frame()
    assert seen == [None]


def test_operator_read_three_times_computes_once_per_frame() -> None:
    op = Counter()
    # The second frame has the same index, as in a second loop.
    for expected in (1, 2):
        frame.begin_frame(CTX)
        assert [op.process() for _ in range(3)] == [expected] * 3
        frame.end_frame()
    assert op.frames == [CTX, CTX]


def test_operator_outside_a_frame_computes_every_time() -> None:
    op = Counter()
    frame.begin_frame(CTX)
    op.process()
    frame.end_frame()
    assert [op.process(), op.process()] == [2, 3]
    assert op.frames[-1].mode == "offline"


def test_operator_that_raised_is_not_cached() -> None:
    class Flaky(BaseProcessingOperator[int]):
        broken = True

        def compute(self, frame: frame.FrameContext) -> int:
            if self.broken:
                raise ValueError
            return 5

    op = Flaky()
    frame.begin_frame(CTX)
    with pytest.raises(ValueError):
        op.process()
    op.broken = False
    assert op.process() == 5


def test_overriding_process_says_what_to_do() -> None:
    with pytest.raises(TypeError, match=r"Old overrides process\(\).*compute\(self, frame\)"):

        class Old(BaseProcessingOperator[int]):
            def process(self) -> int:
                return 1


def test_rng_depends_on_seed_and_index_only() -> None:
    first = frame.rng(CTX).random(4).tolist()
    assert frame.rng(replace(CTX, t=9.0, mode="live")).random(4).tolist() == first
    assert frame.rng(replace(CTX, index=1)).random(4).tolist() != first
    assert frame.rng(replace(CTX, seed=8)).random(4).tolist() != first
    assert frame.rng(replace(CTX, seed=-1)).random(4).tolist() != first
    with pytest.raises(RuntimeError):
        frame.rng()
    frame.begin_frame(CTX)
    assert frame.rng().random(4).tolist() == first


def test_clock_counts_frames_and_measures_dt() -> None:
    clock = frame.FrameClock(fps=20, mode="offline", seed=3)
    frames = [clock.advance(t, audio_time=t) for t in (2.0, 2.5, 1.0)]
    assert [f.index for f in frames] == [0, 1, 2]
    assert [f.dt for f in frames] == [0.05, 0.5, 0.0]
    assert frames[1] == frame.FrameContext(1, 2.5, 0.5, 20.0, 2.5, 3, "offline")
