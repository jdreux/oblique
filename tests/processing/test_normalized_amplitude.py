import numpy as np
import pytest

from oblique.processing import normalized_amplitude as mod


class DummyInput:
    def __init__(self, data):
        self._data = data

    def peek(self, channels=None):  # pragma: no cover - signature placeholder
        return self._data


def test_normalized_amplitude_curves() -> None:

    data = np.ones((4, 1), dtype=np.float32) * 0.5

    op = mod.NormalizedAmplitudeOperator(DummyInput(data))
    assert 0.0 < op.process() <= 1.0

    for curve in (
        mod.CurveType.SQRT,
        mod.CurveType.LOG,
        mod.CurveType.SIGMOID,
    ):
        op = mod.NormalizedAmplitudeOperator(DummyInput(data), curve=curve)
        assert op.process() > 0.0

    op = mod.NormalizedAmplitudeOperator(DummyInput(None))
    assert op.process() == 0.0

    op = mod.NormalizedAmplitudeOperator(DummyInput("bad"))
    with pytest.raises(ValueError):
        op.process()


def test_normalized_amplitude_edge_cases() -> None:

    op = mod.NormalizedAmplitudeOperator(DummyInput(np.array([])))
    assert op.process() == 0.0

    op = mod.NormalizedAmplitudeOperator(DummyInput(np.zeros(4)))
    assert op.process() == 0.0

    op = mod.NormalizedAmplitudeOperator(DummyInput(np.array([0.1, 0.1])))
    assert op.process() > 0.0
