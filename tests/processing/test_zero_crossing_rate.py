import numpy as np

from oblique.processing.zero_crossing_rate import ZeroCrossingRate


class DummyAudio:
    def __init__(self, data: np.ndarray) -> None:
        self._data = data

    def peek(self) -> np.ndarray:
        return self._data


def test_zero_crossing_rate_basic() -> None:
    audio = DummyAudio(np.array([1.0, -1.0, 1.0, -1.0]))
    zcr = ZeroCrossingRate(audio)
    assert np.isclose(zcr.process(), 0.75)


def test_zero_crossing_rate_empty() -> None:
    audio = DummyAudio(np.array([]))
    zcr = ZeroCrossingRate(audio)
    assert zcr.process() == 0.0


def test_zero_crossing_rate_none_and_stereo() -> None:
    audio_none = DummyAudio(None)
    zcr = ZeroCrossingRate(audio_none)
    assert zcr.process() == 0.0

    stereo = np.array([[1.0, 1.0], [-1.0, -1.0], [1.0, 1.0], [-1.0, -1.0]])
    zcr = ZeroCrossingRate(DummyAudio(stereo))
    assert np.isclose(zcr.process(), 0.75)
