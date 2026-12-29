"""Where audio comes from: a file, a live device, a test signal or silence.

A source owns an :class:`~oblique.inputs.audio.timeline.AudioTimeline`. :func:`open_source`
builds one from a source string, and :func:`override` swaps the source of every audio input
a patch builds. Importing this module does not load ``sounddevice``.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import numpy as np
import soundfile as sf

from oblique.core.errors import media_not_found
from oblique.core.logger import debug, error, info
from oblique.core.paths import resolve_asset_path

from .testsignals import SIGNAL_NAMES, SR, ensure_test_audio
from .timeline import ArrayTimeline, AudioTimeline, sample_index

SUPPORTED_FORMATS = (".wav", ".flac", ".aiff", ".aif", ".ogg")
SPEC_FORMS = (
    f"'patch', 'test:<{'|'.join(SIGNAL_NAMES)}>', 'device:<name>' "
    f"or the path of a file ending in {', '.join(SUPPORTED_FORMATS)}"
)

Status = Literal["ok", "lost", "ended"]


class AudioDeviceError(RuntimeError):
    """No sound card to capture from: none matches, or PortAudio cannot open one."""


class AudioSource(Protocol):
    timeline: AudioTimeline

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def advance_to(self, t: float) -> None:
        """Offline: load up to *t*. Live: does nothing."""

    def status(self) -> Status: ...


class _Source:
    """Shared by the built-in sources. Several inputs may use one source."""

    live = False  # True when samples arrive on their own clock
    name = ""

    def __init__(self) -> None:
        self._users: set[int] = set()

    def attach(self, user: object) -> None:
        """Start the source for *user*. A user joining others does not restart it."""
        if not self._users - {id(user)}:
            self.start()
        self._users.add(id(user))

    def detach(self, user: object) -> None:
        self._users.discard(id(user))
        if not self._users:
            self.stop()

    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError


class FileSource(_Source):
    """A whole audio file in memory. Reads are exact for any time."""

    def __init__(self, path: str) -> None:
        super().__init__()
        if not path.lower().endswith(SUPPORTED_FORMATS):
            raise ValueError(
                f"Unsupported audio file format for '{path}'. Supported formats are: {', '.join(SUPPORTED_FORMATS)}"
            )
        candidates = [Path(path)]
        if not candidates[0].is_absolute():
            asset = resolve_asset_path(path)
            if asset not in candidates:
                candidates.append(asset)
        found = next((candidate for candidate in candidates if candidate.exists()), None)
        if found is None:
            raise media_not_found("Audio", path, [candidate.resolve() for candidate in candidates])

        self.path = self.name = str(found)
        try:
            data, samplerate = sf.read(self.path, dtype="float32", always_2d=True)
        except Exception as exc:
            message = f"Failed to read audio file '{self.path}': {exc}"
            info(message)
            raise RuntimeError(message) from exc
        self.timeline = ArrayTimeline(data, samplerate)

    @property
    def length(self) -> int:
        """Samples in the file."""
        return len(self.timeline.data)

    def start(self) -> None:
        self.timeline.reset()

    def stop(self) -> None:
        pass

    def advance_to(self, t: float) -> None:
        self.timeline.seek(sample_index(t, self.timeline.samplerate))

    def status(self) -> Status:
        return "ended" if self.timeline.head_sample > self.length else "ok"


class SilenceSource(_Source):
    """Endless zeros."""

    name = "silence"
    length = None

    def __init__(self, samplerate: int = SR, channels: int = 2) -> None:
        super().__init__()
        self.timeline = ArrayTimeline(np.zeros((0, channels), dtype=np.float32), samplerate)

    def start(self) -> None:
        self.timeline.reset()

    def stop(self) -> None:
        pass

    def advance_to(self, t: float) -> None:
        self.timeline.seek(sample_index(t, self.timeline.samplerate))

    def status(self) -> Status:
        return "ok"


class DeviceSource(_Source):
    """A live capture device. ``head_time`` counts the samples captured since :meth:`start`.

    All of the device's channels go to the timeline, at the device's own sample rate.
    """

    live = True
    length = None

    def __init__(self, device_id: int | None = None) -> None:
        super().__init__()
        try:
            import sounddevice

            self._sd = sounddevice
            self.device_id = device_id
            device = self.device_info()
        except Exception as exc:
            raise AudioDeviceError(f"Cannot open an audio capture device: {exc}") from exc
        self.timeline = AudioTimeline(int(device.get("default_samplerate", 44100)), device.get("max_input_channels", 1))
        self.blocksize = 0  # 0 lets PortAudio choose
        self._stream: Any = None
        self._running = False
        self._arrived = threading.Condition()

    def device_info(self) -> dict[str, Any]:
        return cast("dict[str, Any]", self._sd.query_devices(self.device_id, "input"))

    @property
    def name(self) -> str:  # type: ignore[override]
        try:
            return self.device_info().get("name", f"Unknown Device {self.device_id}")
        except Exception:
            return f"Device {self.device_id}"

    @property
    def latency(self) -> float:
        """The open stream's input latency in seconds, 0 while closed."""
        return float(self._stream.latency) if self._stream is not None else 0.0

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            return
        self.timeline.reset()
        self._stream = self._sd.InputStream(
            device=self.device_id,
            channels=self.timeline.channels,
            samplerate=self.timeline.samplerate,
            blocksize=self.blocksize,
            dtype=np.float32,
            callback=self._callback,
            latency="low",
        )
        self._running = True
        self._stream.start()

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def advance_to(self, t: float) -> None:
        pass

    def status(self) -> Status:
        return "ok"

    def wait_for(self, sample: int, timeout: float) -> bool:
        """Block until the head reaches *sample*. Returns False after *timeout* seconds."""
        with self._arrived:
            return self._arrived.wait_for(lambda: self.timeline.head_sample >= sample, timeout)

    def _callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if status:
            debug(f"Audio callback status: {status}")
        if not self._running:
            return
        try:
            self.timeline.write(indata)
            with self._arrived:
                self._arrived.notify_all()
        except Exception as exc:
            error(f"Error in audio callback: {exc}")


def _parse(spec: str) -> tuple[str, str]:
    kind, colon, name = spec.partition(":")
    if colon and kind == "test" and name in SIGNAL_NAMES:
        return "test", name
    if colon and kind == "device" and name:
        return "device", name
    if spec.lower().endswith(SUPPORTED_FORMATS) and not (colon and kind in ("test", "device")):
        return "file", spec
    raise ValueError(f"Unknown audio source '{spec}'. Use {SPEC_FORMS}.")


def open_source(spec: str) -> AudioSource:
    """Build the source an audio source string names.

    ``patch`` is not a source: it means "leave the patch's own", which :func:`override` handles.
    """
    if spec == "patch":
        raise ValueError(f"'patch' names no source of its own. Use {SPEC_FORMS}.")
    kind, name = _parse(spec)
    if kind == "device":
        from .core.audio_device_input import find_audio_device_like

        descriptor = find_audio_device_like(name)
        if descriptor is None:
            raise AudioDeviceError(f"No audio capture device matches pattern '{name}'.")
        return DeviceSource(descriptor.id)
    if kind == "test":
        return SilenceSource() if name == "silence" else FileSource(str(ensure_test_audio(name)))
    return FileSource(name)


class _Override:
    """An active override. All inputs built under it share one source, so they stay in step."""

    def __init__(self, spec: str) -> None:
        self.spec = spec
        self._source: AudioSource | None = None

    def source(self) -> AudioSource:
        if self._source is None:
            self._source = open_source(self.spec)
        return self._source


_active: _Override | None = None


def set_audio_override(spec: str | None) -> None:
    """Make audio inputs built from now on use *spec*. ``None`` or ``patch`` removes the override.

    Raises :class:`ValueError` for an unknown string. Nothing is opened until an input is built.
    """
    global _active
    if spec is None or spec == "patch":
        _active = None
        return
    _parse(spec)
    _active = _Override(spec)


@contextmanager
def override(spec: str | None) -> Iterator[None]:
    """:func:`set_audio_override` for the length of a ``with`` block.

    Inputs built inside keep their source after the block ends. ``None`` changes nothing,
    while ``patch`` turns off an outer override.
    """
    global _active
    previous = _active
    try:
        if spec is not None:
            set_audio_override(spec)
        yield
    finally:
        _active = previous


def override_source() -> AudioSource | None:
    """The source inputs must use now, or ``None`` when no override is set."""
    return None if _active is None else _active.source()
