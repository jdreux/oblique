import importlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, cast

import numpy as np

from oblique.core.logger import debug, info

from .. import devices as device_streams
from ..sources import AudioDeviceError, DeviceSource, override_source
from .source_audio_input import SourceAudioInput

if TYPE_CHECKING:
    from .audio_device_channel_input import AudioDeviceChannelInput


class _LazySoundDevice:
    """``sounddevice``, imported on first use: an override must work without PortAudio."""

    def __getattr__(self, name: str) -> Any:
        return getattr(importlib.import_module("sounddevice"), name)


sd: Any = _LazySoundDevice()


class AudioDeviceInput(SourceAudioInput):
    """
    Input class that reads audio from a real-time audio device (sound card, BlackHole, etc.).
    Supports multi-channel audio and device selection.
    """

    def __init__(
        self,
        device_id: Optional[int] = None,
        channels: Optional[List[int]] = None,
        samplerate: int = 44100,
        chunk_size: int = 256,  # ~5.3ms at 48kHz, for real time performance.
        pattern: Optional[str] = None,
    ) -> None:
        """
        Initialize the audio device input.

        :param device_id: ID of the audio device to use. If None, uses default input device.
        :param channels: List of channel indices to capture. If None, captures all channels.
        :param samplerate: Sample rate in Hz.
        :param chunk_size: Number of samples per chunk.
        :param pattern: A regular expression for the device's name, instead of ``device_id``.
        """
        source = override_source()
        self._overridden = source is not None
        if source is None:
            wanted = max(channels) + 1 if channels else None
            source = DeviceSource(device_id, pattern=pattern, channels=wanted, samplerate=samplerate)
        super().__init__(source, chunk_size, channels=channels, wrap_channels=self._overridden)
        self.device_id = device_id
        # The device's native rate is used, whatever was asked for.
        self.samplerate = source.timeline.samplerate
        self._max_channels = source.timeline.channels

    def start(self) -> None:
        """
        Start the audio input stream.
        """
        if not self._overridden and not self.source.is_open and not self.source.lost:
            try:
                with device_streams.lock:
                    self._configure_device()
            except ValueError:
                raise
            except Exception as exc:
                if not device_streams.missing_ok():
                    raise
                debug(f"The device cannot be asked about itself: {exc}")
        super().start()

    def _configure_device(self) -> None:
        """Check the channel selection and pick a block size the device is happy with."""
        device_info = self.source.device_info()
        if self._channel_indices is not None:
            if not [ch for ch in self._channel_indices if ch < self._max_channels]:
                device_name = device_info.get("name", "Unknown Device")
                raise ValueError(
                    f"No valid channels selected. Device {device_name} has {self._max_channels} channels "
                    f"(0-{self._max_channels - 1}), but requested channels {self._channel_indices}."
                )

        # Don't force small buffers if the device doesn't support them
        latency = device_info.get("default_low_input_latency", 0.01)
        if latency > 0:
            self.chunk_size = max(self.chunk_size, int(latency * self.samplerate))
        self.source.blocksize = self.chunk_size

    def next_chunk(self, channels: Optional[List[int]] = None) -> np.ndarray:
        """
        Read the next chunk of audio data, advancing the buffer position.

        ``read()`` calls this. A live device that sends nothing for 100 ms yields zeros.

        :param channels: List of channel indices to return. If None, uses the default channel selection.
        :return: Numpy array of shape (chunk_size, selected_channels)
        """
        if not self._running:
            raise RuntimeError("AudioDeviceInput not started. Call start() first.")
        return super().next_chunk(channels)

    def get_channel_audio_input(self, channels: List[int]) -> "AudioDeviceChannelInput":
        """
        Get a new AudioDeviceChannelInput instance that captures only the specified channels.
        """
        from .audio_device_channel_input import AudioDeviceChannelInput

        return AudioDeviceChannelInput(from_device=self, channels=channels)

    @property
    def sample_rate(self) -> int:
        """
        Get the sample rate of the input source in Hz.
        :return: Sample rate in Hz.
        """
        return self.samplerate

    @property
    def num_channels(self) -> int:
        """
        Get the number of audio channels in the input source.
        :return: Number of channels (1 for mono, 2 for stereo, etc.).
        """
        # Return the number of selected channels, not the total device channels
        if self._channel_indices is not None:
            return len(self._channel_indices)
        return self._max_channels

    @property
    def device_name(self) -> str:
        """
        Get a human-readable name for the input device/source.
        :return: Human-readable device name.
        """
        return self.source.name


def get_channel_names(device_id: int) -> List[str]:
    """
    Get channel names for a specific audio device.
    This is particularly useful for devices like Elektron gear via Overbridge.

    :param device_id: ID of the audio device
    :return: List of channel names, or generic names if not available
    """
    try:
        device_info = cast(Dict[str, Any], sd.query_devices(device_id, "input"))
        max_channels = device_info.get("max_input_channels", 1)
        device_name = device_info.get("name", "Unknown Device")

        # TODO: sounddevice doesn't expose channel names, find a way to retrive channel names
        channel_names = [f"Channel {device_name} {i}" for i in range(max_channels)]

        # Ensure we don't exceed the actual number of channels
        return channel_names[:max_channels]

    except Exception:
        # Fallback to generic names
        device_info = cast(Dict[str, Any], sd.query_devices(device_id, "input"))
        max_channels = device_info.get("max_input_channels", 1)
        return [f"Channel {i}" for i in range(max_channels)]


@dataclass(frozen=True)
class AudioDeviceDescriptor:
    """Describe an audio capture device returned by :mod:`sounddevice`."""

    id: int
    name: str
    backend: str
    max_input_channels: int
    default_samplerate: float

    def create_input(
        self,
        *,
        channels: Optional[List[int]] = None,
        samplerate: Optional[int] = None,
        chunk_size: int = 256,
    ) -> "AudioDeviceInput":
        """Return an :class:`AudioDeviceInput` bound to this descriptor."""

        effective_samplerate = samplerate or int(self.default_samplerate)
        return AudioDeviceInput(
            device_id=self.id,
            channels=channels,
            samplerate=effective_samplerate,
            chunk_size=chunk_size,
        )


def iter_audio_devices() -> Iterable[AudioDeviceDescriptor]:
    """Yield available audio capture devices with basic metadata."""

    try:
        with device_streams.lock:  # not while the list is being made anew
            hostapis = sd.query_hostapis()
            all_devices = sd.query_devices()
        hostapi_names = [str(api.get("name", "Unknown")) for api in hostapis]
    except Exception as exc:  # pragma: no cover - depends on host system
        raise AudioDeviceError(f"Unable to enumerate audio devices: {exc}") from exc

    for index, raw_device in enumerate(all_devices):
        device_info = cast(Dict[str, Any], raw_device)
        max_channels = int(device_info.get("max_input_channels", 0))
        if max_channels <= 0:
            continue

        hostapi_index = int(device_info.get("hostapi", 0))
        backend = hostapi_names[hostapi_index] if 0 <= hostapi_index < len(hostapi_names) else "Unknown"

        yield AudioDeviceDescriptor(
            id=index,
            name=str(device_info.get("name", f"Device {index}")),
            backend=backend,
            max_input_channels=max_channels,
            default_samplerate=float(device_info.get("default_samplerate", 44100.0)),
        )


def find_audio_device_like(pattern: str) -> Optional[AudioDeviceDescriptor]:
    """Return the first device whose name matches ``pattern`` (case-insensitive)."""

    try:
        expression = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:  # pragma: no cover - defensive validation
        raise ValueError(f"Invalid regular expression '{pattern}': {exc}") from exc

    matches = [device for device in iter_audio_devices() if expression.search(device.name)]
    if not matches:
        return None

    matches.sort(
        key=lambda device: (device.max_input_channels, device.default_samplerate, -device.id),
        reverse=True,
    )
    return matches[0]


def audio_device_like(
    pattern: str,
    *,
    channels: Optional[List[int]] = None,
    samplerate: Optional[int] = None,
    chunk_size: int = 256,
) -> "AudioDeviceInput":
    """Create an :class:`AudioDeviceInput` from the first device matching ``pattern``.

    Under an audio override no device is looked up. In a running show a device that is not there
    gives an input that is silent until it appears.
    """

    if override_source() is not None:
        return AudioDeviceInput(channels=channels, samplerate=samplerate or 44100, chunk_size=chunk_size)

    descriptor = find_audio_device_like(pattern)
    if descriptor is None:
        if not device_streams.missing_ok():
            raise AudioDeviceError(
                f"No audio capture device matches pattern '{pattern}'.",
            )
        return AudioDeviceInput(
            channels=channels, samplerate=samplerate or 44100, chunk_size=chunk_size, pattern=pattern
        )

    return descriptor.create_input(
        channels=channels,
        samplerate=samplerate,
        chunk_size=chunk_size,
    )


def list_audio_devices() -> List[Dict[str, Any]]:
    """
    List all available audio input devices with their capabilities.

    :return: List of dictionaries containing device information
    """
    devices: List[Dict[str, Any]] = []
    for descriptor in iter_audio_devices():
        channel_names = get_channel_names(descriptor.id)
        devices.append(
            {
                "id": descriptor.id,
                "name": descriptor.name,
                "backend": descriptor.backend,
                "max_input_channels": descriptor.max_input_channels,
                "default_samplerate": descriptor.default_samplerate,
                "hostapi": descriptor.backend,
                "channel_names": channel_names,
                "num_channels": len(channel_names),
            }
        )
    return devices


def print_audio_devices() -> None:
    """
    Print a detailed table of available audio input devices with channel details.
    """
    devices = list_audio_devices()

    if not devices:
        info("No audio input devices found.")
        return

    info("\n" + "=" * 100)
    info("AUDIO INPUT DEVICES - CHANNEL INFORMATION")
    info("=" * 100)

    for device in devices:
        info(f"\nDevice ID: {device['id']}")
        info(f"Name: {device['name']}")
        info(f"Sample Rate: {int(device['default_samplerate'])} Hz")
        info(f"Host API: {device['backend']}")
        info(f"Total Channels: {device['num_channels']}")
        info("-" * 80)

        # Create channel table
        info("Channel Table:")
        info(f"{'Index':<6} {'Name':<20} {'Type':<15}")
        info("-" * 80)

        for i, channel_name in enumerate(device["channel_names"]):
            # Determine channel type based on actual channel configuration
            num_channels = device["num_channels"]
            if num_channels == 1:
                channel_type = "Mono"
            elif num_channels == 2:
                channel_type = "Stereo" if i < 2 else "N/A"
            else:
                # For multi-channel devices like Elektron gear
                if i < num_channels - 2:
                    channel_type = "Individual"
                else:
                    channel_type = "Mix"

            info(f"{i:<6} {channel_name:<20} {channel_type:<15}")

        info("")


if __name__ == "__main__":
    import sys
    import time

    # Check if listing devices was requested
    if len(sys.argv) > 1:
        if sys.argv[1] == "--list-devices":
            print_audio_devices()
            sys.exit(0)

    # Test device input
    info("Testing audio device input...")
    print_audio_devices()

    # Use default device
    input_device = AudioDeviceInput(chunk_size=2048)
    input_device.start()
    info(f"Device Input - Samplerate: {input_device.samplerate}, Channels: {input_device.num_channels}")

    try:
        for i in range(10):
            chunk = input_device.read()
            debug(f"Chunk {i}: shape={chunk.shape}, mean={chunk.mean():.4f}")
            time.sleep(0.1)
    except KeyboardInterrupt:
        info("\nStopping...")
    finally:
        input_device.stop()
