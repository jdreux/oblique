"""Ramps, easing, and the score of hits, drops and breaks."""

from types import SimpleNamespace

import pytest

from oblique import Ease, Score, breath, ramp, smooth
from oblique.core.frame import FrameContext, begin_frame, end_frame
from oblique.modules.generative.field import FieldModule, FieldParams


def frames(seconds: float, fps: float = 30.0, start: float = 0.0):
    for i in range(round(seconds * fps)):
        t = start + i / fps
        begin_frame(FrameContext(index=i, t=t, dt=1 / fps, fps=fps, audio_time=t, seed=0, mode="offline"))
        try:
            yield t
        finally:
            end_frame()


def test_ramps_have_soft_ends() -> None:
    assert [smooth(x) for x in (-1.0, 0.0, 0.5, 1.0, 2.0)] == [0.0, 0.0, 0.5, 1.0, 1.0]
    assert smooth(0.1) < 0.1 and smooth(0.9) > 0.9
    assert [ramp(t, 2.0, 4.0) for t in (1.0, 3.0, 5.0)] == [0.0, 0.5, 1.0]


def test_breath_comes_back_after_its_period() -> None:
    seen = [breath(2.0) for _ in frames(2.0)]
    assert seen[0] == pytest.approx(0.0) and seen[30] == pytest.approx(1.0)
    assert [breath(2.0, offset=0.5) for _ in frames(0.1)][0] == pytest.approx(1.0)


@pytest.mark.parametrize("fps", [30.0, 60.0])
def test_ease_is_the_same_at_any_frame_rate(fps: float) -> None:
    ease = Ease(0.0, tau=0.5)
    for _ in frames(1.0, fps):
        ease.to(1.0)
    assert ease.value == pytest.approx(1.0 - 2.718281828**-2, abs=1e-4)


def _score_over(seconds: float, kicks: list[float], read) -> list:
    f = SimpleNamespace(kick_count=0, kick_age=99.0, mid=0.0)
    score, seen = Score(f), []  # type: ignore[arg-type]
    for t in frames(seconds):
        gone = [k for k in kicks if k <= t + 1e-6]
        f.kick_count, f.kick_age = len(gone), t - gone[-1] if gone else 99.0
        seen.append(read(score))
    return seen


def test_the_score_keeps_itself_up_to_date() -> None:
    kicks = [1.0, 1.5, 2.0, 2.5, 5.0, 5.5]
    seen = _score_over(6.0, kicks, lambda s: (s.drums, s.drop, s.since, s.kicks[0]))

    at = lambda t: seen[round(t * 30)]  # noqa: E731
    assert at(0.9)[:2] == (False, 0)
    assert at(1.0)[:2] == (True, 1)
    assert at(4.0)[:2] == (False, 1)
    assert at(5.0)[:2] == (True, 2)
    assert at(2.0)[2] == pytest.approx(1.0, abs=0.04)
    assert at(1.2)[3] == pytest.approx(0.2, abs=0.04)


def test_reading_the_score_twice_in_a_frame_moves_it_once() -> None:
    twice = _score_over(2.0, [1.0], lambda s: (s.since, s.since, s.kicks[0])[1:])
    assert twice == _score_over(2.0, [1.0], lambda s: (s.since, s.kicks[0]))


def test_phase_goes_on_when_the_speed_changes() -> None:
    speed = [2.0]
    module = FieldModule(FieldParams(width=16, height=9, speed=lambda: speed[0]))
    assert module.phase("speed", 10.0) == 20.0  # a fixed speed is t * speed, wherever it starts
    assert module.phase("speed", 11.0) == 22.0
    speed[0] = 0.0
    assert module.phase("speed", 12.0) == pytest.approx(22.0)
    speed[0] = -1.0
    assert module.phase("speed", 13.0) == pytest.approx(21.0)
    assert module.phase("speed", 1.0) == -1.0  # a jump back starts again
