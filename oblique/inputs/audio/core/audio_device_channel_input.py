from typing import TYPE_CHECKING, List, Optional

import numpy as np

from oblique.core.logger import debug

from ..timeline import AudioTimeline, ChannelView
from .base_audio_input import BaseAudioInput

if TYPE_CHECKING:
    from ..sources import AudioSource
    from .audio_device_input import AudioDeviceInput


class AudioDeviceChannelInput(BaseAudioInput):
    """
    Input class that wraps a parent AudioDeviceInput and filters for specific channels.
    This allows creating multiple channel-specific inputs from a single audio device.
    Useful for routing different channels to different modules or processing chains.
    """

    def __init__(
        self,
        from_device: "AudioDeviceInput",
        channels: List[int],
    ) -> None:
        """
        Initialize the channel-specific audio input.

        :param from_device: The parent AudioDeviceInput to delegate to
        :param channels: List of channel indices to capture from the parent
        :param chunk_size: Override chunk size. If None, uses parent's chunk size
        """
        # Use parent's chunk size if not specified
        chunk_size = from_device.chunk_size

        super().__init__(chunk_size=chunk_size)

        self.from_device = from_device
        self.channels = channels
        debug(f"AudioDeviceChannelInput: {self.channels}")

    @property
    def source(self) -> "AudioSource":
        return self.from_device.source

    @property
    def timeline(self) -> AudioTimeline:
        """The device's timeline, narrowed to this input's channels."""
        timeline = self.from_device.source.timeline
        columns = self.from_device._columns(self.channels, timeline.channels)
        return ChannelView(timeline, columns)

    @property
    def is_started(self) -> bool:
        return self.from_device.is_started

    def advance_to(self, t: float) -> None:
        self.from_device.advance_to(t)

    def next_chunk(self) -> np.ndarray:
        return self.from_device.next_chunk(channels=self.channels)

    @property
    def is_live(self) -> bool:
        return self.from_device.is_live

    def played(self, chunk: np.ndarray) -> None:
        self.from_device.played(chunk)

    def start(self) -> None:
        """
        Start the channel input. This is a no-op since we delegate to parent.
        The parent should already be started.
        """
        if not self.from_device.is_started:
            self.from_device.start()

    def stop(self) -> None:
        """
        Stop the channel input. This is a no-op since we delegate to parent.
        The parent manages its own lifecycle.
        """
        # We don't stop the parent since other channel inputs might be using it
        self.from_device.stop()

    def read(self, channels: Optional[List[int]] = None) -> np.ndarray:
        """
        Read the next chunk of audio data for the specified channels.

        :param channels: List of channel indices relative to this input's channel selection.
                       If None, returns all channels configured for this input.
        :return: Numpy array of shape (chunk_size, selected_channels)
        """
        # Get all channels from parent, filtering handled by parent.
        return self.from_device.read(channels=self.channels)

    def peek(self, n_buffers: int = 1, channels: Optional[List[int]] = None) -> Optional[np.ndarray]:
        """
        Return the most recently captured chunk or up to the last n_buffers chunks concatenated.

        :param n_buffers: Number of previous chunks to return (concatenated). If None, returns the most recent chunk.
        :param channels: List of channel indices relative to this input's channel selection.
                       If None, returns all channels configured for this input.
        :return: Numpy array of shape (n*chunk_size, selected_channels) or None if not available
        """
        # Get all channels from parent
        return self.from_device.peek(n_buffers, channels=self.channels)

    @property
    def sample_rate(self) -> int:
        """
        Get the sample rate of the input source in Hz.
        :return: Sample rate in Hz.
        """
        return self.from_device.sample_rate

    @property
    def num_channels(self) -> int:
        """
        Get the number of audio channels in this channel-specific input.
        :return: Number of channels configured for this input.
        """
        return len(self.channels)

    @property
    def device_name(self) -> str:
        """
        Get a human-readable name for the input device/source.
        :return: Human-readable device name with channel information.
        """
        parent_name = self.from_device.device_name
        channel_str = ", ".join(str(ch) for ch in self.channels)
        return f"{parent_name} (channels: {channel_str})"
