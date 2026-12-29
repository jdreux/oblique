import numpy as np

from oblique.processing import envelope as mod


def test_envelope_smoothing() -> None:

    values = [1.0, 0.0]

    def input_fn() -> float:
        return values.pop(0) if values else 0.0

    env = mod.Envelope(input_fn, decay=0.5)
    assert np.isclose(env.process(), 0.5)
    assert np.isclose(env.process(), 0.25)
