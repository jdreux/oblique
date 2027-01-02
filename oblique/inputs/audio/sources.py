"""Where audio comes from: a file, a live device, a test signal or silence.

A source owns an :class:`~oblique.inputs.audio.timeline.AudioTimeline`. :func:`open_source`
builds one from a source string, and :func:`override` swaps the source of every audio input
a patch builds. Importing this module does not load ``sounddevice``.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import numpy as np
import soundfile as sf

from oblique.core.errors import media_not_found
from oblique.core.logger import debug, info, warning
from oblique.core.paths import resolve_asset_path

from . import devices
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
    main: list[int] | None = None  # the channels that are the whole sound, if it also has parts of it
    heard_elsewhere = False  # True when it has speakers of its own, so that it is not played here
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

    PortAudio collects the sound in a buffer of its own, and a thread fetches it from there. Python must not
    be called for each block instead: while it is busy it answers the sound card too late, which other programs
    that use the same device, such as Ableton Live, can hear as gaps.

    A device that goes away makes :meth:`status` ``lost``. Silence then runs into the timeline in
    real time, so that analysis comes to rest, and a thread of the source looks for the device by
    its name once a second until it is back. A device that is not there to begin with is treated
    the same way while :func:`~oblique.inputs.audio.devices.missing_ok` says so, as in a running
    show, and raises :class:`AudioDeviceError` otherwise.

    Parameters
    ----------
    device_id:
        PortAudio's number of the device; the default input with neither this nor *pattern*.
    pattern:
        A regular expression for the device's name, any case.
    channels, samplerate:
        The shape of the timeline if the device is not there to tell.
    """

    live = True
    length = None

    STALL_SECONDS = 0.75  # without a block: lost
    FIRST_BLOCK_SECONDS = 2.0  # the first block of a new stream may take longer
    RETRY_SECONDS = 1.0
    TICK_SECONDS = 0.01
    FETCH_SECONDS = 0.002  # between two looks into PortAudio's buffer, which holds some 40 ms

    def __init__(
        self,
        device_id: int | None = None,
        *,
        pattern: str | None = None,
        channels: int | None = None,
        samplerate: int = 44100,
    ) -> None:
        super().__init__()
        self.device_id = device_id
        self.pattern = pattern
        self.overflows = 0  # input blocks that PortAudio said it had lost samples before
        self.blocksize = 0  # 0 lets PortAudio choose
        self._lost = False
        self._name = pattern or ("Default input" if device_id is None else f"Device {device_id}")
        self._stream: Any = None
        self._latency = 0.0
        self._fetcher: threading.Thread | None = None
        self._generation = 0  # of the stream; what an older one says is ignored
        self._failure: str | None = None
        self._heard_at: float | None = None
        self._opened_at = 0.0
        self._silent_from = (0.0, 0)  # when the device went, and the head then
        self._running = False
        self._halt = threading.Event()
        self._keeper: threading.Thread | None = None
        self._arrived = threading.Condition()
        try:
            import sounddevice

            self._sd = sounddevice
            devices.guard_exit(sounddevice)
            with devices.lock:
                device = self._found()
        except Exception as exc:
            if not devices.missing_ok():
                raise AudioDeviceError(f"Cannot open an audio capture device: {exc}") from exc
            warning(f"The audio input '{self._name}' is not there ({str(exc).rstrip('.')}). Starting without it.")
            device = {"default_samplerate": samplerate, "max_input_channels": channels or 2}
            self._lost = True
        self.timeline = AudioTimeline(int(device.get("default_samplerate", 44100)), device.get("max_input_channels", 1))

    def device_info(self) -> dict[str, Any]:
        """What PortAudio knows of the device now. With a pattern, :attr:`device_id` is updated."""
        if self.pattern is not None:
            from .core.audio_device_input import find_audio_device_like

            found = find_audio_device_like(self.pattern)
            if found is None:
                raise AudioDeviceError(f"No audio capture device matches pattern '{self.pattern}'.")
            self.device_id = found.id
        return cast("dict[str, Any]", self._sd.query_devices(self.device_id, "input"))

    def _found(self) -> dict[str, Any]:
        """:meth:`device_info`, remembering the name, by which alone the device is looked for later."""
        device = self.device_info()
        if device.get("name"):
            self._name = str(device["name"])
            if self.pattern is None:  # not whatever is the default, or has this number, next time
                self.pattern = f"^{re.escape(self._name)}$"
        return device

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._name

    @property
    def latency(self) -> float:
        """The open stream's input latency in seconds, 0 while closed."""
        return self._latency if self._stream is not None else 0.0

    @property
    def is_open(self) -> bool:
        return self._running

    @property
    def lost(self) -> bool:
        return self._lost

    @property
    def healthy(self) -> bool:
        return self._stream is not None

    def status(self) -> Status:
        return "lost" if self._lost else "ok"

    def start(self) -> None:
        if self._running:
            return
        self.timeline.reset()
        with devices.lock:
            self._running = True
            devices.add(self)
            if self._lost:
                self._fall_silent()
            else:
                try:
                    self._open()
                except Exception as exc:
                    if not devices.missing_ok():
                        self._running = False
                        devices.remove(self)
                        raise
                    self._lose(f"it cannot be opened: {exc}")
        self._halt = threading.Event()
        self._keeper = threading.Thread(target=self._keep, args=(self._halt,), name="audio-keeper", daemon=True)
        self._keeper.start()

    def stop(self) -> None:
        self._halt.set()
        with devices.lock:
            self._running = False
            self._close()
            devices.remove(self)
        if self._keeper is not None and self._keeper is not threading.current_thread():
            self._keeper.join(timeout=2.0)
        self._keeper = None

    def advance_to(self, t: float) -> None:
        pass

    def suspend(self) -> bool:
        self._close()
        return True

    def resume(self) -> None:
        if self._running and not self._lost:
            try:
                self._open()
            except Exception as exc:
                self._lose(f"it cannot be opened again: {exc}")

    def wait_for(self, sample: int, timeout: float) -> bool:
        """Block until the head reaches *sample*. Returns False after *timeout* seconds, at once if lost."""
        with self._arrived:
            self._arrived.wait_for(lambda: self.timeline.head_sample >= sample or self._lost, timeout)
            return self.timeline.head_sample >= sample

    # -- the stream, always under devices.lock --------------------------------

    def _open(self) -> None:
        device = self.device_info()
        channels = min(self.timeline.channels, int(device.get("max_input_channels", self.timeline.channels)))
        rate = self.timeline.samplerate
        try:
            self._open_at(rate, channels)
        except Exception:
            own = int(device.get("default_samplerate", rate))
            if own == rate:
                raise
            self._open_at(own, channels)  # resampled into the timeline

    def _open_at(self, rate: int, channels: int) -> None:
        self._generation += 1
        self._failure = None
        self._heard_at = None
        # Not the stream's own figure, which is the size of PortAudio's buffer: that is fetched long before it is full.
        self._latency = float(self.device_info().get("default_low_input_latency", 0.0))
        stream = self._sd.InputStream(
            device=self.device_id,
            channels=channels,
            samplerate=rate,
            blocksize=self.blocksize,
            dtype=np.float32,
            finished_callback=self._finished_for(self._generation),
            latency="low",
        )
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._stream = stream
        self._opened_at = time.monotonic()
        arguments = (stream, self._generation, rate)
        self._fetcher = threading.Thread(target=self._fetch, args=arguments, name="audio-fetcher", daemon=True)
        self._fetcher.start()

    def _close(self) -> None:
        stream, self._stream = self._stream, None
        self._generation += 1  # what the old stream still says does not count
        if stream is None:
            return
        if self._fetcher is not None:
            self._fetcher.join()  # a stream must not be read while it is closed; no read waits
            self._fetcher = None
        for end in (getattr(stream, "abort", stream.stop), stream.close):
            try:
                end()
            except Exception as exc:
                debug(f"Closing the audio input: {exc}")

    def _fetch(self, stream: Any, generation: int, rate: int) -> None:
        """Move what *stream* has collected to the timeline until it is closed."""
        wanted = self.timeline.samplerate
        resample = None if rate == wanted else _Resampler(rate, wanted)
        try:
            while generation == self._generation:
                ready = stream.read_available
                if not ready:
                    time.sleep(self.FETCH_SECONDS)
                    continue
                block, overflowed = stream.read(ready)
                self._heard_at = time.monotonic()
                if overflowed:
                    self.overflows += 1
                if resample is not None:
                    block = resample(block)
                if block.shape[1] != self.timeline.channels:
                    block = self._fit(block)
                self.timeline.write(block)
                with self._arrived:
                    self._arrived.notify_all()
        except Exception as exc:
            if generation == self._generation:
                self._failure = f"error while reading it: {exc}"

    def _fit(self, block: np.ndarray) -> np.ndarray:
        """*block* with as many channels as the timeline."""
        return block[:, np.arange(self.timeline.channels) % block.shape[1]]

    def _finished_for(self, generation: int) -> Any:
        def finished() -> None:
            if generation == self._generation:
                self._failure = self._failure or "its stream ended"

        return finished

    # -- losing and finding ---------------------------------------------------

    def _lose(self, reason: str) -> None:
        warning(f"The audio input '{self._name}' is lost: {reason}. Looking for it once a second.")
        self._lost = True
        self._close()
        self._fall_silent()

    def _fall_silent(self) -> None:
        self._silent_from = (time.monotonic(), self.timeline.head_sample)
        with self._arrived:
            self._arrived.notify_all()

    def _problem(self, now: float) -> str | None:
        if self._failure is not None:
            return self._failure
        if not getattr(self._stream, "active", True):
            return "its stream stopped"
        if self._heard_at is None:
            silent, allowed = now - self._opened_at, self.FIRST_BLOCK_SECONDS
        else:
            silent, allowed = now - self._heard_at, self.STALL_SECONDS
        return f"nothing has come for {silent:.1f} s" if silent > allowed else None

    def _pad(self) -> None:
        """Write the silence of the time that has passed since the device went."""
        since, head = self._silent_from
        due = head + sample_index(time.monotonic() - since, self.timeline.samplerate) - self.timeline.head_sample
        if due > 0:
            self.timeline.write(np.zeros((due, self.timeline.channels), np.float32))
            with self._arrived:
                self._arrived.notify_all()

    def _keep(self, halt: threading.Event) -> None:
        ticked = time.monotonic()
        retry_at = ticked + self.RETRY_SECONDS
        while not halt.wait(self.TICK_SECONDS):
            try:
                now = time.monotonic()
                if now - ticked > self.STALL_SECONDS / 2:  # the whole process stood still, not the device
                    self._opened_at = now
                    self._heard_at = None if self._heard_at is None else now
                ticked = now
                if not self._lost:
                    if devices.lock.acquire(blocking=False):
                        try:
                            problem = None if self._stream is None or halt.is_set() else self._problem(now)
                            if problem is not None:
                                self._lose(problem)
                                retry_at = now + self.RETRY_SECONDS
                        finally:
                            devices.lock.release()
                    continue
                self._pad()
                if now >= retry_at:
                    retry_at = now + self.RETRY_SECONDS
                    self._look(halt)
                    ticked = time.monotonic()
            except Exception as exc:  # the thread must live as long as the source
                warning(f"Watching the audio input '{self._name}': {type(exc).__name__}: {exc}")

    def _look(self, halt: threading.Event) -> None:
        with devices.lock:
            if halt.is_set():
                return
            devices.refresh(self._sd, self)
            try:
                self._found()
                self._pad()  # up to here, before the callback takes over as the writer
                self._open()
            except Exception as exc:
                self._close()
                debug(f"The audio input '{self._name}' is not back: {exc}")
                return
            self._lost = False
            info(f"The audio input '{self._name}' is back.")


class _Resampler:
    """Turns the blocks of one stream, *rate* samples a second, into *wanted* a second, by linear interpolation.

    It counts samples from the start of the stream. Rounding each block by itself would lose or add a
    part of a sample every time, which is seconds in an hour.
    """

    def __init__(self, rate: int, wanted: int) -> None:
        self._rate = rate
        self._wanted = wanted
        self._taken = 0  # samples of the stream before this block
        self._given = 0
        self._last: np.ndarray | None = None  # the sample before this block

    def __call__(self, block: np.ndarray) -> np.ndarray:
        if len(block) == 0:
            return block
        before = block[:1] if self._last is None else self._last
        known = np.concatenate([before, block])  # its first sample is number taken - 1
        end = (self._taken + len(block) - 1) * self._wanted // self._rate + 1  # up to the newest sample
        # In whole numbers up to the last step, so that nothing is lost however long the stream is
        ahead = np.arange(self._given, end, dtype=np.int64) * self._rate - (self._taken - 1) * self._wanted
        columns = [np.interp(ahead / self._wanted, np.arange(len(known)), column) for column in known.T]
        self._taken += len(block)
        self._given = end
        self._last = block[-1:].copy()  # PortAudio uses the block's memory again
        return np.stack(columns, axis=1).astype(np.float32)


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
        from oblique.inputs.device.elektron.machine_input import open_machine
        from oblique.inputs.device.elektron.machines import MACHINES, identify

        from .core.audio_device_input import find_audio_device_like

        machine = next((entry for entry in MACHINES if entry.name == name.lower()), None)
        descriptor = find_audio_device_like(name) if machine is None else None
        machine = machine or identify(name if descriptor is None else descriptor.name)
        if machine is not None:
            return open_machine(machine)
        if descriptor is None:
            if not devices.missing_ok():
                raise AudioDeviceError(f"No audio capture device matches pattern '{name}'.")
            return DeviceSource(pattern=name)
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


def active_override() -> object:
    """What stands for the override in force, the same for as long as it is, or ``None`` without one."""
    return _active


@contextmanager
def replacing_override(other: object) -> Iterator[None]:
    """Put *other*, a source string or what :func:`active_override` gave, in place of the override in force.

    It stays after the block, unless that raises: then the one before is back.
    """
    global _active
    previous = _active
    try:
        if isinstance(other, str):
            set_audio_override(other)
        else:
            _active = cast("_Override | None", other)
        yield
    except BaseException:
        _active = previous
        raise


def override_source() -> AudioSource | None:
    """The source inputs must use now, or ``None`` when no override is set."""
    return None if _active is None else _active.source()
