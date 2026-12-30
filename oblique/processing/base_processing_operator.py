from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from typing import TYPE_CHECKING, Any, Generic, TypeVar

import numpy as np

from oblique.core import listening, profiler
from oblique.core.frame import FrameContext, current_frame, frame_serial, unframed_context
from oblique.inputs.audio.timeline import sample_index

if TYPE_CHECKING:
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

T = TypeVar("T")

WARMUP_SECONDS = 2.0  # history a HopOperator rebuilds its state from, and the longest gap it walks


def retention(alpha: float, seconds: float) -> float:
    """
    Share of an exponential average's old value that is left after *seconds*.

    *alpha* is a smoothing factor per step at 60 steps a second, the unit operators take in
    their constructors. It is the time constant ``tau = -(1/60) / ln(1 - alpha)``, so this is
    ``exp(-seconds / tau)``. An alpha of 1 keeps nothing and an alpha of 0 keeps everything;
    values outside [0, 1] are clamped.
    """
    return (1.0 - min(max(alpha, 0.0), 1.0)) ** (60.0 * seconds)


class BaseProcessingOperator(ABC, Generic[T]):
    """
    Abstract base class for all processing operators in Oblique.

    Subclasses implement :meth:`compute`. Patches and modules read the value with
    :meth:`process`, which computes it once per frame however many of them ask.
    """

    # Class attributes, so that a subclass need not call super().__init__().
    _cached_serial: int | None = None
    _cached_value: Any = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if "process" in cls.__dict__:
            raise TypeError(
                f"{cls.__name__} overrides process(), which would run once per reader instead of once per frame. "
                "Rename it to compute(self, frame)."
            )

    def __init__(self) -> None:
        """Initialize the processing operator."""

    @abstractmethod
    def compute(self, frame: FrameContext) -> T:
        """
        Compute the value for *frame*. Called at most once per frame, so state may advance here.
        :param frame: The frame being rendered
        :return: Processed result (type depends on implementation)
        """

    def process(self) -> T:
        """
        Return the value for the current frame, computing it on the first call in the frame.

        All readers in a frame share the returned object, so do not modify it. Outside a frame
        every call computes.
        """
        if listening._tell is not None:
            return listening.read_as(type(self).__name__, self._process)
        return self._process()

    def _process(self) -> T:
        serial = frame_serial()
        if serial is None:
            return self.compute(unframed_context())
        if serial != self._cached_serial:
            with profiler.cpu("audio"):
                self._cached_value = self.compute(current_frame())
            self._cached_serial = serial
        return self._cached_value


class HopOperator(BaseProcessingOperator[T]):
    """
    An operator that advances on the audio clock, so its value does not depend on the frame rate.

    Hop ``k`` ends at sample ``k * hop`` of the timeline. Each compute calls :meth:`step` once
    for every hop between the last one and ``frame.audio_time`` (never past the audio that has
    arrived; outside a frame, up to the timeline's head), then returns :meth:`value`. On a live
    device in a live loop it steps up to the newest sample, less ``frame.audio_delay``.

    In an offline frame it first moves its input's audio to ``frame.audio_time``, as an input
    other than the patch's ``audio_output`` has nobody else to do that.

    On the first call, after a jump backwards or a gap over 2 seconds, it calls :meth:`reset`
    and warms up on the 2 seconds before the current time.

    Subclasses set ``self.audio_input`` and implement :meth:`step`, :meth:`value` and
    :meth:`reset`. ``hop`` and ``window`` are in samples and may be set per instance.
    """

    hop: int = 256
    window: int = 1024
    audio_input: BaseAudioInput

    _cursor: int | None = None  # number of the last hop processed
    _rate: int  # samplerate of the hop grid, known from the first compute
    _epoch: int = 0  # counts restarts, so that followers restart too
    _history: deque[tuple[int, T]] | None = None  # (hop, value), kept only for followers

    @abstractmethod
    def step(self, window: np.ndarray, hop_time: float) -> None:
        """
        Advance by one hop.
        :param window: The ``window`` samples ending at *hop_time*, shaped ``(window, channels)``.
            Samples before time zero are zeros. Do not modify it.
        :param hop_time: Where the hop ends, in seconds of audio
        """

    @abstractmethod
    def value(self) -> T:
        """The value after the last hop, or the initial value before the first."""

    @abstractmethod
    def reset(self) -> None:
        """Forget everything heard so far."""

    def compute(self, frame: FrameContext) -> T:
        audio = self.audio_input
        if frame_serial() is not None and frame.mode == "offline" and not getattr(audio, "is_live", False):
            advance_to = getattr(audio, "advance_to", None)
            if advance_to is not None:
                advance_to(frame.audio_time)
        timeline = audio.timeline
        rate = self._rate = timeline.samplerate
        end_time = timeline.head_time
        if frame_serial() is not None:  # outside a frame, *frame* is a stand-in without a time
            # A sound card runs on its own clock, so its newest sample is "now". Following
            # audio_time, which another clock may drive, would drift behind it.
            if frame.mode == "live" and getattr(self.audio_input, "is_live", False):
                end_time -= frame.audio_delay
            else:
                end_time = min(frame.audio_time, end_time)
        hop, window = self.hop, self.window
        target = max(0, sample_index(end_time, rate)) // hop  # before time zero nothing is heard

        cursor = self._cursor
        if cursor is None or target < cursor or (target - cursor) * hop > WARMUP_SECONDS * rate:
            self._restart()
            cursor = self._cursor = max(0, sample_index(end_time - WARMUP_SECONDS, rate)) // hop

        if target > cursor:
            start = (cursor + 1) * hop - window
            samples = timeline.read_samples(start, target * hop)  # one read for all the windows
            if not isinstance(samples, np.ndarray):
                raise ValueError("Input data must be a numpy ndarray.")
            for k in range(cursor + 1, target + 1):
                at = k * hop - window - start
                self._cursor = k  # first: if the step raises, the next frame goes on after it, and no hop counts twice
                self._advance(k, samples[at : at + window], k * hop / rate)
        self._cursor = target
        return self.value()

    def _advance(self, k: int, window: np.ndarray, hop_time: float) -> None:
        self.step(window, hop_time)
        history = self._history
        if history is not None:
            history.append((k, self.value()))
            while (k - history[0][0]) * self.hop > WARMUP_SECONDS * self._rate:
                history.popleft()

    def _restart(self) -> None:
        self._epoch += 1
        if self._history is not None:
            self._history.clear()
        self.reset()

    def _record_values(self) -> None:
        """Keep the value of every hop from now on, for an operator that follows this one."""
        if self._history is None:
            self._history = deque()

    @property
    def _on_hop_grid(self) -> bool:
        return True
