"""AudioFeatures against synthetic signals with known events."""

import numpy as np
import pytest

from oblique.processing.audio_features import AudioFeatures

SR = 44_100
CHUNK = 512


class FakeAudio:
    """Plays an array the way AudioFileInput does: chunks plus a short history."""

    sample_rate = SR

    def __init__(self, samples: np.ndarray) -> None:
        self.samples = samples[:, None]
        self.position = 0

    def seek(self, t: float) -> None:
        while self.position + CHUNK <= t * SR:
            self.position += CHUNK

    def peek(self, n_buffers: int = 1, channels=None):
        if self.position == 0:
            return None
        return self.samples[max(0, self.position - n_buffers * CHUNK) : self.position]


def _run(samples: np.ndarray, fps: int = 60) -> tuple[AudioFeatures, list[float], list[float]]:
    audio = FakeAudio(samples)
    features = AudioFeatures(audio)  # type: ignore[arg-type]
    kicks, groove = [], []
    for i in range(int(len(samples) / SR * fps)):
        t = i / fps
        audio.seek(t)
        before = features.kick_count
        features.update(t)
        if features.kick_count > before:
            kicks.append(t)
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
    _, found, _ = _run(_kicks(6.0, 0.5, gain), fps)
    expected = np.arange(0.5, 5.6, 0.5)
    assert len(found) == len(expected)
    assert np.all(np.abs(np.array(found) - expected) < 0.045 + 1.0 / fps)  # analysis window plus one frame


def test_pad_is_not_a_groove() -> None:
    t = np.arange(6 * SR) / SR
    pad = 0.2 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 331 * t))
    features, _, groove = _run(pad)
    assert max(groove) < 0.1
    assert features.mid > 0.5


def test_groove_falls_when_kick_stops() -> None:
    _, _, groove = _run(np.concatenate([_kicks(4.0, 0.5), np.zeros(4 * SR)]))
    assert groove[int(3.5 * 60)] > 0.9
    assert groove[-1] < 0.1


def test_silence_stays_at_zero_and_missing_audio_is_safe() -> None:
    features, found, _ = _run(np.zeros(SR))
    assert found == []
    assert features.energy == features.kick == features.hat == 0.0
    assert not np.any(features.spectrum)


def test_repeated_update_for_one_frame_changes_nothing() -> None:
    audio = FakeAudio(_kicks(2.0, 0.5))
    features = AudioFeatures(audio)  # type: ignore[arg-type]
    audio.seek(0.55)
    features.update(0.55)
    first = (features.kick, features.bass, features.kick_count)
    features.update(0.55)
    assert (features.kick, features.bass, features.kick_count) == first
