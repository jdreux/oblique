"""Audio inputs for operator tests: a timeline holding exactly the samples a test gives it."""

import numpy as np

from oblique.inputs.audio.timeline import AudioTimeline


class FakeInput:
    def __init__(self, data=None, sample_rate: int = 44100, channels: int = 1) -> None:
        if data is not None and np.ndim(data) == 2:
            channels = np.shape(data)[1]
        self.sample_rate = sample_rate
        self.timeline = AudioTimeline(sample_rate, channels)
        if data is not None:
            self.write(data)

    def write(self, data) -> None:
        data = np.asarray(data, dtype=np.float32)
        if data.ndim == 1:
            data = np.repeat(data[:, None], self.timeline.channels, axis=1)
        self.timeline.write(data)


def whole(operator, samples: int):
    """Make *operator* analyse exactly *samples* samples in one hop."""
    operator.hop = operator.window = samples
    return operator
