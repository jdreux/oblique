import numpy as np
from fakes import FakeInput, whole

from oblique.processing.zero_crossing_rate import ZeroCrossingRate


def crossing_rate(data):
    op = ZeroCrossingRate(FakeInput(data))
    return whole(op, len(data)) if data is not None and len(data) else op


def test_zero_crossing_rate_basic() -> None:
    zcr = crossing_rate(np.array([1.0, -1.0, 1.0, -1.0]))
    assert np.isclose(zcr.process(), 0.75)


def test_zero_crossing_rate_empty() -> None:
    zcr = crossing_rate(np.array([]))
    assert zcr.process() == 0.0


def test_zero_crossing_rate_none_and_stereo() -> None:
    zcr = crossing_rate(None)
    assert zcr.process() == 0.0

    stereo = np.array([[1.0, 1.0], [-1.0, -1.0], [1.0, 1.0], [-1.0, -1.0]])
    zcr = crossing_rate(stereo)
    assert np.isclose(zcr.process(), 0.75)
