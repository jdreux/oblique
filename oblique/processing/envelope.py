from typing import Any, Callable, Dict

import numpy as np

from oblique.core.frame import FrameContext
from oblique.processing.base_processing_operator import BaseProcessingOperator, HopOperator, retention


class Envelope(HopOperator[float]):
    """
    Generic envelope follower for any 1D input (e.g., amplitude, feature stream).
    Applies exponential smoothing to the input signal.

    ``decay`` is the share of the input taken per step at 60 steps a second: the time constant
    is ``-(1/60) / ln(1 - decay)`` seconds, whatever the frame rate. 1 follows the input at
    once; 0 never moves.

    When ``input_fn`` is a :class:`HopOperator`, or its ``process`` method, the envelope follows
    it hop by hop and is the same at every frame rate. Any other callable is sampled once per
    frame and held over the time since the previous frame.
    """

    metadata: Dict[str, Any] = {
        "name": "Envelope",
        "description": "Generic envelope follower for any 1D input (not just amplitude).",
        "parameters": {"decay": float},
    }

    def __init__(self, input_fn: Callable[[], float], decay: float = 0.1):
        super().__init__()
        self.input_fn = input_fn
        self.decay = decay
        self._value = 0.0
        self._seconds = 0.0  # time the next step covers

        upstream: Any = input_fn
        if getattr(input_fn, "__func__", None) is BaseProcessingOperator.process:
            upstream = getattr(input_fn, "__self__")
        self._source = upstream if isinstance(upstream, HopOperator) and upstream._on_hop_grid else None
        self._source_epoch = 0
        self._seen = 0  # last hop of the source taken in
        if self._source is not None:
            self._source._record_values()

    def step(self, window: np.ndarray, hop_time: float) -> None:
        """Take in one input value, ``window[0]``."""
        keep = retention(self.decay, self._seconds)
        self._value = float((1.0 - keep) * window[0] + keep * self._value)

    def value(self) -> float:
        return self._value

    def reset(self) -> None:
        self._value = 0.0

    @property
    def _on_hop_grid(self) -> bool:
        return self._source is not None

    def compute(self, frame: FrameContext) -> float:
        source = self._source
        if source is None:
            fn: Any = self.input_fn
            x = fn.process() if isinstance(fn, BaseProcessingOperator) else fn()
            self._seconds = frame.dt
            self.step(np.array([x]), frame.t)
            return self._value

        source.process()
        history = source._history
        assert history is not None
        # The source started over, or ran on unheard for longer than it keeps.
        if source._epoch != self._source_epoch or (history and history[0][0] > self._seen + 1):
            self._restart()
            self._source_epoch = source._epoch
            self._seen = 0
        self.hop, self._rate = source.hop, source._rate
        self._seconds = self.hop / self._rate
        for k, x in history:
            if k > self._seen:
                self._advance(k, np.array([x]), k * self._seconds)
                self._seen = k
        return self._value


if __name__ == "__main__":  # pragma: no cover
    import numpy as np

    # Example: follow a noisy sine wave
    t = np.linspace(0, 2 * np.pi, 100)
    signal = np.sin(t) + 0.2 * np.random.randn(100)
    idx = [0]

    def input_fn():
        v = signal[idx[0]]
        idx[0] += 1
        return v if idx[0] < len(signal) else 0.0

    env = Envelope(input_fn, decay=0.2)
    for _ in range(100):
        print(env.process())
