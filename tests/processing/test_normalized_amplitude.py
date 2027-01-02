import numpy as np
import pytest
from fakes import FakeInput, whole

from oblique.processing import normalized_amplitude as mod


class NotAnArray:
    """A broken input whose timeline hands out something that is no array."""

    class timeline:
        samplerate = 44100
        head_time = 1.0

        @staticmethod
        def read_samples(start, stop):
            return "bad"


def amplitude(data, curve=mod.CurveType.NONE):
    op = mod.NormalizedAmplitudeOperator(FakeInput(data), curve=curve)
    return whole(op, len(data)) if data is not None and len(data) else op


def test_normalized_amplitude_curves() -> None:

    data = np.ones((4, 1), dtype=np.float32) * 0.5

    op = amplitude(data)
    assert 0.0 < op.process() <= 1.0

    for curve in (
        mod.CurveType.SQRT,
        mod.CurveType.LOG,
        mod.CurveType.SIGMOID,
    ):
        op = amplitude(data, curve)
        assert op.process() > 0.0

    op = amplitude(None)
    assert op.process() == 0.0

    op = mod.NormalizedAmplitudeOperator(NotAnArray())
    with pytest.raises(ValueError):
        op.process()


def test_normalized_amplitude_edge_cases() -> None:

    op = amplitude(np.array([]))
    assert op.process() == 0.0

    op = amplitude(np.zeros(4))
    assert op.process() == 0.0

    op = amplitude(np.array([0.1, 0.1]))
    assert op.process() > 0.0
