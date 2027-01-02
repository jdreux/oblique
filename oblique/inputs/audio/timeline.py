"""Audio addressed by time.

A timeline holds samples from time zero up to its head. Reads before time zero, past
``head_time`` or older than what the buffer still holds return zeros; they never raise.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Sequence

import numpy as np

HISTORY_SECONDS = 30.0


def sample_index(t: float, samplerate: int) -> int:
    """The sample that starts at time *t*, rounding half up.

    Every time-to-sample conversion goes through here, so adjacent reads share their
    boundary and never lose or repeat a sample.
    """
    return math.floor(t * samplerate + 0.5)


class AudioTimeline:
    """A ring buffer of the last *seconds* of audio, safe for one writer and one reader thread."""

    def __init__(self, samplerate: int, channels: int, seconds: float = HISTORY_SECONDS) -> None:
        self.samplerate = int(samplerate)
        self.channels = int(channels)
        self._buffer = np.zeros((max(1, sample_index(seconds, self.samplerate)), self.channels), dtype=np.float32)
        self._head = 0  # samples written so far
        self._lock = threading.Lock()

    @property
    def head_sample(self) -> int:
        """Samples written so far."""
        return self._head

    @property
    def head_time(self) -> float:
        """Seconds written so far."""
        return self.head_sample / self.samplerate

    def reset(self) -> None:
        with self._lock:
            self._head = 0

    def write(self, frames: np.ndarray) -> None:
        """Append *frames*, shaped ``(n, channels)``."""
        if frames.ndim != 2 or frames.shape[1] != self.channels:
            raise ValueError(f"Expected frames of shape (n, {self.channels}), got {frames.shape}.")
        size = len(self._buffer)
        total = len(frames)
        frames = frames[-size:]
        with self._lock:
            start = (self._head + total - len(frames)) % size
            first = min(len(frames), size - start)
            self._buffer[start : start + first] = frames[:first]
            self._buffer[: len(frames) - first] = frames[first:]
            self._head += total  # published after the copy

    def read_window(self, end_time: float, n: int) -> np.ndarray:
        """The *n* samples that end at *end_time*, shaped ``(n, channels)``."""
        end = sample_index(end_time, self.samplerate)
        return self.read_samples(end - n, end)

    def read_between(self, start: float, end: float) -> np.ndarray:
        """The samples from *start* up to, but not including, *end*."""
        return self.read_samples(sample_index(start, self.samplerate), sample_index(end, self.samplerate))

    def read_samples(self, start: int, stop: int) -> np.ndarray:
        """Samples ``start:stop`` counted from time zero, as a new array."""
        out = np.zeros((max(0, stop - start), self.channels), dtype=np.float32)
        size = len(self._buffer)
        with self._lock:
            first = max(start, self._head - size, 0)
            last = min(stop, self._head)
            if first < last:
                at = first % size
                part = min(last - first, size - at)
                out[first - start : first - start + part] = self._buffer[at : at + part]
                out[first - start + part : last - start] = self._buffer[: last - first - part]
        return out


class ArrayTimeline(AudioTimeline):
    """A timeline over audio that is all in memory. The head can be moved both ways.

    Samples past the end of the array are zeros, so an empty array is endless silence.
    """

    def __init__(self, data: np.ndarray, samplerate: int) -> None:
        self.samplerate = int(samplerate)
        self.channels = data.shape[1]
        self.data = data
        self._head = 0
        self._lock = threading.Lock()

    def reset(self) -> None:
        self._head = 0

    def seek(self, sample: int) -> None:
        self._head = max(0, sample)

    def advance(self, sample: int) -> None:
        """Move the head on to *sample*, never back. Safe while another thread advances it too."""
        with self._lock:
            self._head = max(self._head, sample)

    def write(self, frames: np.ndarray) -> None:
        raise TypeError("This timeline already holds its audio; move its head with seek().")

    def slice(self, start: int, stop: int) -> np.ndarray:
        """Samples ``start:stop`` wherever the head is: what playback is about to send out."""
        out = np.zeros((max(0, stop - start), self.channels), dtype=np.float32)
        first, last = max(start, 0), min(stop, len(self.data))
        if first < last:
            out[first - start : last - start] = self.data[first:last]
        return out

    def read_samples(self, start: int, stop: int) -> np.ndarray:
        out = self.slice(start, stop)
        out[max(0, self._head - start) :] = 0.0
        return out


class ChannelView(AudioTimeline):
    """A read-only view of chosen channels of another timeline."""

    def __init__(self, timeline: AudioTimeline, columns: Sequence[int]) -> None:
        self.samplerate = timeline.samplerate
        self.channels = len(columns)
        self._timeline = timeline
        self._columns = list(columns)

    @property
    def head_sample(self) -> int:
        return self._timeline.head_sample

    def reset(self) -> None:
        raise TypeError("A channel view is read-only.")

    def write(self, frames: np.ndarray) -> None:
        raise TypeError("A channel view is read-only.")

    def read_samples(self, start: int, stop: int) -> np.ndarray:
        return np.ascontiguousarray(self._timeline.read_samples(start, stop)[:, self._columns])

    def slice(self, start: int, stop: int) -> np.ndarray:
        """These channels of :meth:`ArrayTimeline.slice`. Only for audio that is all in memory."""
        return np.ascontiguousarray(self._timeline.slice(start, stop)[:, self._columns])
