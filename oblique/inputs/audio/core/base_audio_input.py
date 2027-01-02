from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, List, Optional

from oblique.inputs.base_input import BaseInput

from ..timeline import sample_index

if TYPE_CHECKING:
    from ..sources import AudioSource
    from ..timeline import AudioTimeline


class BaseAudioInput(BaseInput, ABC):
    """Abstract base class for all audio input sources in Oblique."""

    def __init__(self, chunk_size: int) -> None:
        """Initialize the audio input source."""
        self.chunk_size = chunk_size

    @classmethod
    def made_under(cls) -> object:
        from ..sources import active_override

        return active_override()

    @property
    def source(self) -> "AudioSource":
        """Where this input's audio comes from."""
        raise NotImplementedError

    @property
    def timeline(self) -> "AudioTimeline":
        """This input's audio by time."""
        return self.source.timeline

    @property
    def is_live(self) -> bool:
        """True when audio arrives on its own clock, as from a sound card."""
        return False

    @property
    def is_started(self) -> bool:
        """True between :meth:`start` and :meth:`stop`."""
        return False

    def advance_to(self, t: float) -> None:
        """Offline: make audio up to *t* seconds readable. Live devices ignore it."""
        self.source.advance_to(t)

    def hear_up_to(self, t: float) -> None:
        """
        Live, for audio that is all in memory: make it readable up to *t* seconds, never less than
        before. Unlike :meth:`advance_to` it leaves the read cursor, which playback goes by, alone.
        """
        timeline = self.source.timeline
        timeline.advance(sample_index(t, timeline.samplerate))

    def next_chunk(self) -> Any:
        """The chunk to play next. Call :meth:`played` once it is out."""
        return self.read()

    def played(self, chunk: Any) -> None:
        """Record that *chunk*, from :meth:`next_chunk`, has been played."""

    @property
    @abstractmethod
    def sample_rate(self) -> int:
        """Get the sample rate of the input source in Hz."""
        ...

    @property
    @abstractmethod
    def num_channels(self) -> int:
        """Get the number of audio channels in the input source."""
        ...

    @property
    @abstractmethod
    def device_name(self) -> str:  # type: ignore[override]
        """Return a human-readable name for the input device."""
        ...

    @abstractmethod
    def start(self) -> None:
        """Start the input stream or resource."""
        ...

    @abstractmethod
    def stop(self) -> None:
        """Stop the input stream or resource."""
        ...

    @abstractmethod
    def read(self, channels=None) -> Any:
        """Read data from the input source."""
        ...

    @abstractmethod
    def peek(self, n_buffers: int = 1, channels: Optional[List[int]] = None) -> Any:
        """Return the most recent data chunk without advancing the cursor."""
        ...
