"""AudioFeatures against synthetic signals with known events."""

import time
from contextlib import contextmanager

import numpy as np
import pytest
from fakes import FakeInput

from oblique.core.frame import FrameContext, begin_frame, end_frame
from oblique.inputs.audio import override
from oblique.inputs.audio.core import AudioFileInput
from oblique.inputs.audio.testsignals import PHRASES, ensure_test_audio, groove_kick_times
from oblique.processing.audio_features import AudioFeatures

SR = 44_100
SCALARS = "kick hat kick_count hat_count kick_age bass mid high energy groove tempo_bpm beat_phase section".split()


@contextmanager
def frame_at(t: float, fps: float = 60.0):
    begin_frame(FrameContext(index=0, t=t, dt=1.0 / fps, fps=fps, audio_time=t, seed=0, mode="offline"))
    try:
        yield
    finally:
        end_frame()


def _run(samples: np.ndarray, fps: int = 60) -> tuple[AudioFeatures, list[float], list[float]]:
    """Frame by frame: the features, the times of the frames that saw a new kick, and the groove."""
    features = AudioFeatures(FakeInput(samples))  # type: ignore[arg-type]
    kicks, groove, count = [], [], 0
    for i in range(int(len(samples) / SR * fps)):
        with frame_at(i / fps, fps):
            if features.kick_count > count:
                count = features.kick_count
                kicks.append(i / fps)
            groove.append(features.groove)
    return features, kicks, groove


def _kicks(seconds: float, every: float, gain: float = 0.8) -> np.ndarray:
    out = np.zeros(int(seconds * SR))
    t = np.arange(int(0.3 * SR)) / SR
    hit = np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t / 0.035)))) * np.exp(-t / 0.1) * gain
    for at in np.arange(0.5, seconds - 0.4, every):
        start = int(at * SR)
        out[start : start + len(hit)] += hit
    return out


@pytest.mark.parametrize("fps", [30, 60, 120])
@pytest.mark.parametrize("gain", [0.05, 0.8])
def test_every_kick_is_found_once(fps: int, gain: float) -> None:
    features, found, _ = _run(_kicks(6.0, 0.5, gain), fps)
    expected = np.arange(0.5, 5.6, 0.5)
    assert len(found) == len(expected)
    assert np.all(np.abs(np.array(found) - expected) < 0.045 + 1.0 / fps)  # analysis window plus one frame
    with frame_at(6.0):
        assert np.all(np.abs(np.array(features.kick_times) - expected) < 0.045)
        assert features.tempo_bpm == pytest.approx(120, abs=1)


def test_pad_is_not_a_groove() -> None:
    t = np.arange(6 * SR) / SR
    pad = 0.2 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 331 * t))
    features, _, groove = _run(pad)
    assert max(groove) < 0.1
    with frame_at(6.0):
        assert features.mid > 0.5


def test_groove_falls_when_kick_stops() -> None:
    features, _, groove = _run(np.concatenate([_kicks(4.0, 0.5), np.zeros(4 * SR)]))
    assert groove[int(3.5 * 60)] > 0.9
    assert groove[-1] < 0.1
    with frame_at(7.99):
        assert features.section == 2  # in, then out


@pytest.mark.parametrize("samples", [np.zeros(SR), None], ids=["silence", "no audio yet"])
def test_silence_and_missing_audio_give_zeros(samples) -> None:
    features = AudioFeatures(FakeInput(samples))  # type: ignore[arg-type]
    for i in range(60):
        with frame_at(i / 60):
            for name in SCALARS:
                assert getattr(features, name) == 0, name
            assert features.spectrum == [0.0] * 64
            assert features.kick_times == features.hat_times == []


def test_all_readers_in_a_frame_see_one_state() -> None:
    audio = FakeInput(_kicks(2.0, 0.5))
    features = AudioFeatures(audio)  # type: ignore[arg-type]
    with frame_at(0.55):
        first = (features.kick, features.bass, features.kick_count, features.spectrum)
        audio.write(np.ones(SR))  # more audio arrives mid-frame
        features.update(0.55)
        assert (features.kick, features.bass, features.kick_count, features.spectrum) == first
        assert features.process() is features
        assert first[2] == 1


def test_a_hit_starts_at_one_and_decays_with_a_120_ms_time_constant() -> None:
    features = AudioFeatures(FakeInput(_kicks(2.0, 5.0)))  # type: ignore[arg-type]
    levels, ages = [], []
    for i in range(1, 80):
        with frame_at(i / 60):
            levels.append(features.kick)
            ages.append(features.kick_age)
            phase = features.beat_phase
    heard = [(age, level) for age, level in zip(ages, levels) if level > 0]
    assert heard[0][1] > 0.85 and phase == 0.0  # no tempo from one kick
    for age, level in heard:
        assert level == pytest.approx(np.exp(-age / 0.12))


def test_bind_and_the_names_it_takes() -> None:
    features = AudioFeatures(FakeInput(_kicks(3.0, 0.5)))  # type: ignore[arg-type]
    bound = {name: features.bind(name) for name in SCALARS}
    with frame_at(1.9):
        assert {name: read() for name, read in bound.items()} == {n: float(getattr(features, n)) for n in SCALARS}
        assert bound["kick_count"]() == 3.0 and 0.0 < bound["beat_phase"]() < 1.0
    with pytest.raises(AttributeError, match="no feature 'snare'.*kick.*tempo_bpm"):
        features.bind("snare")


def test_update_only_warns_once(monkeypatch) -> None:
    warnings: list[str] = []
    monkeypatch.setattr("oblique.processing.audio_features.warning", warnings.append)
    features = AudioFeatures(FakeInput(np.zeros(SR)))  # type: ignore[arg-type]
    features.update(0.0)
    features.update(0.1)
    assert len(warnings) == 1


def test_a_jump_rebuilds_from_the_last_two_seconds() -> None:
    audio = FakeInput(_kicks(12.0, 0.5))
    features = AudioFeatures(audio)  # type: ignore[arg-type]
    with frame_at(10.0):
        times = features.kick_times
        assert features.kick_count == len(times) == 4
        assert min(times) > 8.0 and features.section == 1
        assert features.tempo_bpm == pytest.approx(120, abs=1)


def test_hit_times_stay_bounded() -> None:
    features = AudioFeatures(FakeInput(_kicks(29.0, 0.25)))  # type: ignore[arg-type]
    for i in range(29 * 10):
        with frame_at(i / 10, 10):
            features.kick_count
    with frame_at(28.9):
        assert features.kick_count > 64 and len(features.kick_times) == 64


def _groove(fps: int, gain: float = 1.0):
    """Play ``test:groove``: all the kick times, and (t, groove, kicks, tempo) for every frame."""
    with override("test:groove"):
        audio = AudioFileInput("unused.wav")
    audio.timeline.data[:] *= gain
    features = AudioFeatures(audio)
    kicks: list[float] = []
    rows = []
    for i in range(int(46 * fps)):
        t = i / fps
        audio.advance_to(t)
        with frame_at(t, fps):
            kicks += [at for at in features.kick_times if not kicks or at > kicks[-1]]
            rows.append((t, features.groove, features.kick_count, features.tempo_bpm))
    return kicks, np.array(rows)


@pytest.mark.parametrize("gain", [1.0, 0.1])
def test_the_groove_track(gain: float) -> None:
    truth = groove_kick_times()
    assert len(truth) == 64
    kicks, rows = _groove(30, gain)

    delays, used = [], set()
    for at in truth:
        match = next((k for k in kicks if 0.0 <= k - at <= 0.040 and k not in used), None)
        if match is not None:
            used.add(match)
            delays.append(match - at)
    assert len(delays) >= 62
    assert len(kicks) - len(used) <= 2
    assert np.mean(delays) < 0.025

    t, groove, count, tempo = rows.T
    for start, end in ((0.0, 7.6), (23.0, 30.5)):
        assert groove[(t >= start) & (t <= end)].max() < 0.1
    for first, last in ((truth[0], truth[31]), (truth[32], truth[63])):
        assert groove[(t >= first) & (t <= first + 2.0)].max() > 0.9
        assert groove[(t >= first + 2.0) & (t <= last)].min() > 0.9
    assert tempo[count >= 8][0] == pytest.approx(126, abs=1)


def test_kick_times_do_not_depend_on_the_frame_rate() -> None:
    at_30 = _groove(30)[0]
    assert at_30 == _groove(60)[0] == _groove(120)[0]


@pytest.mark.extended
def test_it_costs_under_half_a_millisecond_a_frame() -> None:
    with override("test:groove"):
        audio = AudioFileInput("unused.wav")
    features = AudioFeatures(audio, num_bands=64)
    batches = []
    for batch in range(5):
        start = time.process_time()
        for i in range(batch * 60, (batch + 1) * 60):
            audio.advance_to(8.0 + i / 60)
            with frame_at(8.0 + i / 60):
                features.spectrum
        batches.append((time.process_time() - start) / 60)
    assert min(batches[1:]) < 0.5e-3, f"{min(batches[1:]) * 1e3:.2f} ms"


def test_phrases_have_parts_but_no_groove() -> None:
    features = AudioFeatures(AudioFileInput(str(ensure_test_audio("phrases"))))
    groove, energy = [], []
    for i in range(46 * 30):
        with frame_at(i / 30, 30):
            groove.append(features.groove)
            energy.append(features.energy)

    def mean(start: str, end: str) -> float:
        return float(np.mean(energy[int(PHRASES[start] + 2) * 30 : int(PHRASES[end]) * 30]))

    assert max(groove) < 0.5 and features.section == 0
    assert min(mean("dense", "hush"), mean("full", "end")) > mean("hush", "full") + 0.2
