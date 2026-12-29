from pathlib import Path
from typing import List, Optional

import numpy as np

from oblique.core.logger import debug, info
from oblique.core.paths import resolve_asset_path

from ..sources import SUPPORTED_FORMATS, FileSource, override_source
from .source_audio_input import SourceAudioInput

__all__ = ["SUPPORTED_FORMATS", "AudioFileInput"]


class AudioFileInput(SourceAudioInput):
    """
    Input class that reads audio from a file for testing and prototyping.
    """

    ends_with_source = True

    def __init__(self, file_path: str, chunk_size: int = 1024) -> None:
        """
        :param file_path: Path to the audio file to read. Ignored under an audio override.
        :param chunk_size: Number of samples per read.
        """
        source = override_source()
        if source is None:
            source = FileSource(file_path)
        super().__init__(source, chunk_size)
        self.file_path = getattr(source, "path", source.name)
        self.samplerate = source.timeline.samplerate
        self.channels = source.timeline.channels

    @property
    def _buffer(self) -> Optional[np.ndarray]:
        """The decoded file, or ``None`` after ``stop()``. ``projects/umbra/render.py`` reads it."""
        return None if self._stopped else self.source.timeline.data

    def read(self, channels=None) -> np.ndarray:
        """
        Read the next chunk of audio data, advancing the buffer position.
        :param channels: Ignored for file input (all channels are returned).
        :return: Numpy array of shape (chunk_size, channels), shorter or empty at the end of the file.
        """
        chunk = self.next_chunk()
        self.played(chunk)
        return chunk

    def next_chunk(self, channels=None) -> np.ndarray:
        if self._stopped:
            raise RuntimeError("AudioFileInput not started. Call start() first.")
        return super().next_chunk()

    def peek(self, n_buffers: int = 1, channels: Optional[List[int]] = None) -> Optional[np.ndarray]:
        """
        Return up to the last n_buffers chunks. Does not advance the buffer position.
        :param n_buffers: Number of chunks to return (concatenated).
        :param channels: Ignored for file input (all channels are returned).
        :return: Numpy array of shape (n*chunk_size, channels) or None if not available
        """
        return super().peek(n_buffers)

    @property
    def sample_rate(self) -> int:
        """
        Get the sample rate of the input source in Hz.
        :return: Sample rate in Hz.
        """
        return int(self.samplerate)

    @property
    def num_channels(self) -> int:
        """
        Get the number of audio channels in the input source.
        :return: Number of channels (1 for mono, 2 for stereo, etc.).
        """
        return self.channels

    @property
    def device_name(self) -> str:
        """
        Get a human-readable name for the input device/source.
        :return: Human-readable device name.
        """
        return f"File: {Path(self.file_path).name}"


if __name__ == "__main__":
    import sys
    import time

    file_path = (
        sys.argv[1]
        if len(sys.argv) > 1
        else str(resolve_asset_path("projects/demo/audio/Just takes one try mix even shorter [master]19.06.2025.wav"))
    )
    input_device = AudioFileInput(file_path, chunk_size=2048)
    input_device.start()
    info(f"File Input - Samplerate: {input_device.samplerate}, Channels: {input_device.channels}")
    for i in range(5):
        chunk = input_device.read()
        debug(f"Chunk {i}: shape={chunk.shape}, mean={chunk.mean():.4f}")
        time.sleep(0.1)
    input_device.stop()
