"""The behaviour file and device inputs share: a read cursor over a source's timeline."""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

import numpy as np

from oblique.core.building import is_reused
from oblique.core.logger import warning

from ..timeline import AudioTimeline, ChannelView
from .base_audio_input import BaseAudioInput

if TYPE_CHECKING:
    from ..sources import AudioSource

_READ_TIMEOUT = 0.1  # seconds to wait for a live block


class SourceAudioInput(BaseAudioInput):
    """An audio input backed by an :class:`~oblique.inputs.audio.sources.AudioSource`.

    ``read()`` returns the chunk after this input's cursor. The timeline head is what has
    been heard (files) or captured (devices), and ``peek()`` looks back from it.
    """

    HISTORY_SIZE = 4  # chunks that peek() can return
    ends_with_source = False  # True: read() returns a short, then empty, chunk at the end of a file

    def __init__(
        self,
        source: "AudioSource",
        chunk_size: int,
        channels: Optional[List[int]] = None,
        wrap_channels: bool = False,
    ) -> None:
        super().__init__(chunk_size=chunk_size)
        self._source = source
        self._channel_indices = getattr(source, "main", None) if channels is None else channels
        self._wrap_channels = wrap_channels  # override: channel i is source channel i % n
        self._cursor = 0
        self._running = False
        self._stopped = False

    # -- time -------------------------------------------------------------

    @property
    def source(self) -> "AudioSource":
        return self._source

    @property
    def timeline(self) -> AudioTimeline:
        """The source's timeline, narrowed to this input's channels."""
        timeline = self._source.timeline
        columns = self._columns(None, timeline.channels)
        if columns is None or columns == list(range(timeline.channels)):
            return timeline
        return ChannelView(timeline, columns)

    @property
    def is_live(self) -> bool:
        return getattr(self._source, "live", False)

    def advance_to(self, t: float) -> None:
        self._source.advance_to(t)
        if not self._source.live:
            self._cursor = self._source.timeline.head_sample

    @property
    def input_latency(self) -> float:
        """Seconds between a sound reaching a live device and its samples arriving, 0 if unknown."""
        return getattr(self._source, "latency", 0.0)

    # -- lifecycle --------------------------------------------------------

    @property
    def is_started(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running and is_reused(self):
            return  # a patch that starts its input itself was reloaded: the audio runs on
        self._source.attach(self)
        self._cursor = self._source.timeline.head_sample
        self._running = True
        self._stopped = False

    def stop(self) -> None:
        self._source.detach(self)
        self._cursor = 0
        self._running = False
        self._stopped = True

    # -- data -------------------------------------------------------------

    def read(self, channels: Optional[List[int]] = None) -> np.ndarray:
        chunk = self.next_chunk(channels)
        self.played(chunk)
        return chunk

    def next_chunk(self, channels: Optional[List[int]] = None) -> np.ndarray:
        source = self._source
        start = self._cursor
        stop = start + self.chunk_size
        if source.live:
            # Stay at most HISTORY_SIZE chunks behind the newest sample.
            start = max(start, source.timeline.head_sample - self.HISTORY_SIZE * self.chunk_size)
            stop = start + self.chunk_size
            if not source.wait_for(stop, _READ_TIMEOUT):
                return self._select(np.zeros((self.chunk_size, source.timeline.channels), np.float32), channels)
            data = source.timeline.read_samples(start, stop)
        else:
            if self.ends_with_source and source.length is not None:
                stop = max(start, min(stop, source.length))
            data = source.timeline.slice(start, stop)
        self._cursor = stop
        return self._select(data, channels)

    def played(self, chunk: np.ndarray) -> None:
        """Move the head of a file or silence up to what has been handed out."""
        timeline = self._source.timeline
        if not self._source.live:
            timeline.advance(self._cursor)

    def peek(self, n_buffers: int = 1, channels: Optional[List[int]] = None) -> Optional[np.ndarray]:
        """The last ``n_buffers`` chunks before the head, or ``None`` if there is no audio yet."""
        head = self._source.timeline.head_sample
        if self._stopped or n_buffers <= 0 or head == 0:
            return None
        if n_buffers > self.HISTORY_SIZE:
            warning(f"peek: requested n_buffers {n_buffers} is greater than chunk history max size {self.HISTORY_SIZE}")
            n_buffers = self.HISTORY_SIZE
        start = max(0, head - n_buffers * self.chunk_size)
        return self._select(self._source.timeline.read_samples(start, head), channels)

    def _columns(self, channels: Optional[List[int]], available: int) -> Optional[List[int]]:
        """Source columns for *channels* (default: this input's), or ``None`` for all."""
        selected = channels if channels is not None else self._channel_indices
        if selected is None:
            return None
        if self._wrap_channels:
            return [channel % available for channel in selected]
        valid = [channel for channel in selected if 0 <= channel < available]
        if not valid:
            raise ValueError(f"No valid channels selected. Available: 0-{available - 1}, requested: {selected}")
        return valid

    def _select(self, data: np.ndarray, channels: Optional[List[int]]) -> np.ndarray:
        columns = self._columns(channels, data.shape[1])
        return np.ascontiguousarray(data if columns is None else data[:, columns], dtype=np.float32)
