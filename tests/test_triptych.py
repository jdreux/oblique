"""The three pieces of the triptych render, and their track and score hold together."""

import importlib
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from oblique.processing import score as score_module
from oblique.processing.score import Score
from projects.triptych import track
from tests.conftest import create_gpu_context
from tests.utils.suites import core_only

_PIECES = ("halo", "morphogen", "sounding")


@pytest.fixture(scope="module")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("cache")


@pytest.mark.parametrize("name", core_only(_PIECES, "sounding"))
def test_piece_renders_and_reacts(name: str, cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from oblique.core.frame_analysis import analyze_frame
    from oblique.core.headless_renderer import HeadlessRenderer

    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(cache))
    monkeypatch.delenv("TRIPTYCH_TRACK", raising=False)
    monkeypatch.delenv("TRIPTYCH_DEVICE", raising=False)
    create_gpu_context().release()
    patch = importlib.import_module(f"projects.triptych.{name}.patch")

    start = 15.5  # half a second before the first kick
    with HeadlessRenderer(patch.oblique_patch, 160, 90) as renderer:
        frames = list(renderer.iter_frames([start + i / 15 for i in range(18)], 15))

    assert all(np.isfinite(frame).all() for frame in frames)
    seen = analyze_frame(frames[-1])
    assert not seen["is_blank"] and not seen["is_saturated"]
    assert np.abs(frames[-1] - frames[0]).max() > 0.1


def test_track_has_the_structure_it_promises(cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import soundfile as sf

    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(cache))
    sound, rate = sf.read(track.ensure_track())

    assert rate == track.SR
    assert len(sound) / rate == pytest.approx(track.BARS * track.BAR + track.TAIL, abs=0.01)
    assert 0.5 < np.abs(sound).max() < 1.0

    def low(bar: int) -> float:
        """Level below 100 Hz in one bar."""
        part = sound[int(bar * track.BAR * rate) : int((bar + 1) * track.BAR * rate)].mean(axis=1)
        return float(np.linalg.norm(np.fft.rfft(part)[: int(100 * track.BAR)]))

    kicks = [low(bar) for bar in range(track.BARS) if track.has_kick(bar)]
    others = [low(bar) for bar in range(track.BARS) if not track.has_kick(bar)]
    assert min(kicks) > 3 * max(others)


def test_score_counts_drops_and_ends_them(monkeypatch: pytest.MonkeyPatch) -> None:
    dt = 1 / 60
    monkeypatch.setattr(score_module, "current_frame", lambda: SimpleNamespace(dt=dt))
    features = SimpleNamespace(kick_count=0, kick_age=0.0, mid=0.0)
    score = Score(features)  # type: ignore[arg-type]
    drums = {}
    for frame in range(int(8 / dt)):
        t = frame * dt
        # Kicks every half second from 1 to 3 s and again from 5 to 7 s
        times = [k / 2 for k in (*range(2, 6), *range(10, 14)) if k / 2 <= t + 1e-9]
        features.kick_count = len(times)
        features.kick_age = t - times[-1] if times else 0.0
        score.update(t)
        drums[round(t, 3)] = (score.drums, score.drop)

    assert drums[0.5] == (False, 0)
    assert drums[1.0] == (True, 1)
    assert drums[2.9] == (True, 1)
    assert drums[4.0] == (False, 1)
    assert drums[5.0] == (True, 2)
    assert drums[7.9] == (False, 2)
    assert math.isclose(score.kicks[1] - score.kicks[0], 0.5, abs_tol=0.02)
