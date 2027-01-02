"""An Elektron machine as an input whose channels have names."""

from __future__ import annotations

import weakref
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from oblique.core.errors import ObliqueError, add_warning
from oblique.core.frame import current_frame, frame_serial
from oblique.core.logger import info, warning
from oblique.inputs.audio import devices
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.core.source_audio_input import SourceAudioInput
from oblique.inputs.audio.sources import AudioSource, DeviceSource, SilenceSource, override_source
from oblique.inputs.audio.timeline import AudioTimeline, ChannelView
from oblique.inputs.device.elektron.machines import (
    MACHINES,
    MOST_INPUTS,
    Channel,
    Machine,
    get_machine,
    identify,
    unknown_channel,
    with_inputs,
)

if TYPE_CHECKING:
    from oblique.inputs.base_input import BaseInput
    from oblique.processing.hits import Hits

_RATE = 48_000  # of every machine in Overbridge mode
_HISTORY_SECONDS = 8.0  # of up to 42 channels
_sources: weakref.WeakValueDictionary[str, _MachineSource] = weakref.WeakValueDictionary()
_ANY = "|".join(machine.pattern for machine in MACHINES)


def elektron(machine: str | None = None, names: Mapping[str, str] | None = None) -> ElektronInput:
    """
    An Elektron machine with its channels by name::

        box = elektron("tonverk", names={"kick": "track 1"})
        ring = RingModule(RingParams(..., radius=lambda: 0.2 + 0.2 * box["kick"].hit))
        return ObliquePatch(audio_output=box, tick_callback=lambda t: ring)

    *machine* is a name such as ``tonverk``, ``digitakt 2`` or ``syntakt``. Without it, the input is
    whichever machine is plugged in. *names* gives channels names of your own.

    In a show a machine that is not there is silent, and is heard as soon as it is plugged in. In a
    render the input is silent unless ``--audio`` names a track or a recording. A recording with the
    machine's own channels is split as the machine is; of any other, every channel is the whole sound.
    """
    return ElektronInput(None if machine is None else get_machine(machine).name, dict(names or {}))


class ElektronInput(SourceAudioInput):
    """What :func:`elektron` returns. As an audio input by itself it is the main mix."""

    def __init__(self, machine: str | None = None, names: dict[str, str] | None = None) -> None:
        self._given = None if machine is None else get_machine(machine)
        self.names = dict(names or {})
        source = override_source()
        overridden = source is not None
        if source is None:
            source = self._own_source()
        super().__init__(source, chunk_size=256, channels=[0, 1], wrap_channels=overridden or not source.live)
        self._made: dict[str, ElektronChannel] = {}
        self._lacking: set[tuple[str, str]] = set()
        for name in self.names.values():
            self._check(name)

    def _own_source(self) -> AudioSource:
        if devices.in_show():
            return open_machine(self._given)
        message = "Outside a show the Elektron input is silent."
        hint = "Render with --audio test:groove, or with a recording of the machine."
        warning(f"{message} {hint}")
        add_warning(ObliqueError("AUDIO_DEVICE_NOT_FOUND", message, hint))
        return SilenceSource(_RATE)

    # -- The machine -----------------------------------------------------------

    @property
    def machine(self) -> Machine | None:
        """The machine that is heard, else the one that was asked for, ``None`` if neither is known."""
        if isinstance(self._source, _MachineSource):  # perhaps another than this patch was made for
            return self._source.machine or self._given
        return self._given or with_inputs(self._source.timeline.channels)

    @property
    def state(self) -> str:
        """``ok``, ``waiting`` for the machine, ``partial`` if it does not send every channel, or ``stand-in``."""
        return self._source.state if isinstance(self._source, _MachineSource) else "stand-in"

    # -- The channels ----------------------------------------------------------

    def __getitem__(self, name: str) -> ElektronChannel:
        """The channel *name*: one of :attr:`names`, or the machine's own, such as ``track 1`` or ``main``."""
        if name not in self._made:
            target = self.names.get(name, name)
            self._check(target)
            self._made[name] = ElektronChannel(self, name, target)
        return self._made[name]

    def _check(self, name: str) -> None:
        machines = MACHINES if self._given is None else (self._given,)
        if all(machine.find(name) is None for machine in machines):
            raise unknown_channel(name, machines)

    @property
    def channels(self) -> list[str]:
        """The names of the machine's channels. Of a Tonverk's while it is not known which machine it is."""
        return [channel.name for channel in (self.machine or MACHINES[0]).channels]

    @property
    def tracks(self) -> list[ElektronChannel]:
        """The channels that are tracks, in order."""
        return [self[c.name] for c in (self.machine or MACHINES[0]).channels if c.kind == "track"]

    def _view(self, name: str) -> AudioTimeline:
        """The sound of the machine's channel *name*, silent if this machine has none of that name."""
        self._wake()
        timeline = self._source.timeline
        machine = self.machine
        channel = machine.find(name) if machine is not None else None
        if machine is None or (channel is not None and timeline.channels <= 2 < machine.inputs):
            return ChannelView(timeline, list(range(min(2, timeline.channels))))  # the whole sound
        if channel is not None and channel.inputs[-1] < timeline.channels:
            return ChannelView(timeline, list(channel.inputs))
        if channel is None:
            if (machine.name, name) not in self._lacking:
                self._lacking.add((machine.name, name))
                warning(f"{machine.label} has no channel '{name}': it stays silent.")
        return _Silence(timeline, [0])

    def _wake(self) -> None:
        """Start listening, in a patch that plays something else and so leaves this input to itself."""
        if self.is_live and not self._running and frame_serial() is not None and current_frame().mode == "live":
            self.start()

    def describe(self) -> dict[str, Any]:
        """The machine and its channels as JSON data, each with its loudness now."""
        return HeardMachine(self.source, self.machine, self.state, self.names).describe()

    # -- As an audio input -----------------------------------------------------

    @property
    def timeline(self) -> AudioTimeline:
        self._wake()
        return super().timeline

    @property
    def sample_rate(self) -> int:
        return self._source.timeline.samplerate

    @property
    def num_channels(self) -> int:
        return 2

    @property
    def device_name(self) -> str:
        source = self._source
        found = source.device if isinstance(source, _MachineSource) else None
        return found or (self._given.label if self._given else "Elektron machine")


class ElektronChannel(BaseAudioInput):
    """
    One named channel of an :class:`ElektronInput`.

    It is an audio input, for ``AudioFeatures(box["track 1"])`` and every other operator. ``level``,
    ``hit``, ``hits``, ``age``, ``count``, ``bind()`` and ``hop`` are those of its
    :class:`~oblique.processing.hits.Hits`.
    """

    def __init__(self, box: ElektronInput, name: str, target: str) -> None:
        super().__init__(chunk_size=box.chunk_size)
        self.box, self.name = box, name
        self._target = target
        self._hits: Hits | None = None

    @property
    def heard(self) -> Hits:
        """What is heard on it: its loudness and its hits."""
        if self._hits is None:
            from oblique.processing.hits import Hits

            self._hits = Hits(self, name=self.name)
        return self._hits

    @property
    def level(self) -> float:
        return self.heard.level

    @property
    def hit(self) -> float:
        return self.heard.hit

    @property
    def hits(self) -> list[float]:
        return self.heard.hits

    @property
    def age(self) -> float:
        return self.heard.age

    @property
    def count(self) -> int:
        return self.heard.count

    def bind(self, name: str) -> Callable[[], float]:
        """One of the numbers above as a function, for use as a module's value."""
        return self.heard.bind(name)

    # -- As an audio input -----------------------------------------------------

    @property
    def source(self) -> AudioSource:
        return self.box.source

    @property
    def timeline(self) -> AudioTimeline:
        return self.box._view(self._target)

    @property
    def is_live(self) -> bool:
        return self.box.is_live

    @property
    def is_started(self) -> bool:
        return self.box.is_started

    @property
    def sample_rate(self) -> int:
        return self.box.sample_rate

    @property
    def num_channels(self) -> int:
        return self.timeline.channels

    @property
    def device_name(self) -> str:
        return f"{self.box.device_name}: {self.name}"

    def start(self) -> None:
        self.box.start()

    def stop(self) -> None:
        """Does nothing: other channels may still be read, and the machine's input is stopped by itself."""

    def _columns(self) -> list[int]:
        return self.timeline._columns  # type: ignore[attr-defined]

    def next_chunk(self) -> np.ndarray:
        return self._heard_part(self.box.next_chunk(channels=self._columns()))

    def played(self, chunk: np.ndarray) -> None:
        self.box.played(chunk)

    def read(self, channels: list[int] | None = None) -> np.ndarray:
        return self._heard_part(self.box.read(channels=self._columns()))

    def peek(self, n_buffers: int = 1, channels: list[int] | None = None) -> np.ndarray | None:
        chunk = self.box.peek(n_buffers, channels=self._columns())
        return None if chunk is None else self._heard_part(chunk)

    def _heard_part(self, chunk: np.ndarray) -> np.ndarray:
        return np.zeros_like(chunk) if isinstance(self.timeline, _Silence) else chunk


def open_machine(machine: Machine | None) -> AudioSource:
    """The sound of *machine*, or of whichever is plugged in. One that runs already is shared, not interrupted."""
    pattern = _ANY if machine is None else machine.pattern
    running = _sources.get(pattern)
    if running is not None and running.is_open:
        return running
    _sources[pattern] = source = _MachineSource(pattern, MOST_INPUTS if machine is None else machine.inputs)
    return source


def heard_machines(inputs: Iterable[BaseInput]) -> list[HeardMachine]:
    """The machines that *inputs* hear, whatever sort of input each is."""
    own = [item for item in inputs if isinstance(item, ElektronInput)]
    found = [HeardMachine(item.source, item.machine, item.state, item.names) for item in own]
    sources = {id(item.source) for item in own}
    for item in inputs:
        source = item.source if isinstance(item, SourceAudioInput) else None
        if isinstance(source, _MachineSource) and id(source) not in sources:
            sources.add(id(source))
            found.append(HeardMachine(source, source.machine, source.state, {}))
    return found


@dataclass(frozen=True)
class HeardMachine:
    source: AudioSource
    machine: Machine | None
    state: str  # as ElektronInput.state
    names: Mapping[str, str]  # that the patch gave its channels

    def describe(self) -> dict[str, Any]:
        """The machine and its channels as JSON data, each with its loudness now."""
        machine, timeline = self.machine, self.source.timeline
        levels = np.sqrt(np.mean(timeline.read_window(timeline.head_time, 2048) ** 2, axis=0))
        own: dict[str, list[str]] = {}
        for given, target in self.names.items():
            channel = machine.find(target) if machine is not None else None
            own.setdefault(channel.name if channel is not None else target, []).append(given)

        def entry(channel: Channel) -> dict[str, Any]:
            sent = levels if len(levels) <= 2 else levels[channel.inputs[0] : channel.inputs[-1] + 1]
            level = float(sent.max()) if len(sent) else 0.0
            data = {
                "name": channel.name,
                "label": channel.label,
                "kind": channel.kind,
                "names": own.get(channel.name, []),
            }
            return {**data, "level": round(level, 4)}

        return {
            "machine": None if machine is None else machine.name,
            "label": None if machine is None else machine.label,
            "device": self.source.device if isinstance(self.source, _MachineSource) else None,
            "state": self.state,
            "channels": [] if machine is None else [entry(channel) for channel in machine.channels],
        }


class _Silence(ChannelView):
    """The clock of another timeline, without its sound."""

    def read_samples(self, start: int, stop: int) -> np.ndarray:
        return np.zeros((max(0, stop - start), self.channels), dtype=np.float32)


class _MachineSource(DeviceSource):
    """A machine's sound device, on a timeline that is always *width* channels wide.

    What the machine does not send is silent, as when it is plugged in without Overbridge. An input that asks
    for no channels hears the main mix, and it is not played here: it comes out of the machine, and where the
    computer plays into the machine, it would go round.
    """

    main = [0, 1]  # on every machine
    heard_elsewhere = True

    def __init__(self, pattern: str, width: int) -> None:
        self.device = ""  # its name, once it has been found
        self.sent = 0  # channels of the open stream
        super().__init__(pattern=pattern, channels=width, samplerate=_RATE)
        self.timeline = AudioTimeline(self.timeline.samplerate, width, _HISTORY_SECONDS)
        if not self.device:
            self._name = "Elektron machine" if pattern == _ANY else get_machine_label(pattern)

    @property
    def machine(self) -> Machine | None:
        """Which one it is, or is waited for. ``None`` while that can be any."""
        return identify(self.device) or next((entry for entry in MACHINES if entry.pattern == self.pattern), None)

    @property
    def state(self) -> str:
        if self.lost or not self.device:
            return "waiting"
        return "partial" if self.partial else "ok"

    @property
    def partial(self) -> bool:
        """Whether the machine that is heard sends less than all its channels."""
        machine = identify(self.device)
        first_rytm = machine is not None and machine.name == "analog rytm" and self.sent == 10  # no external in
        return machine is not None and 0 < self.sent < machine.inputs and not first_rytm

    def _found(self) -> dict[str, Any]:
        device = super()._found()
        self.device = str(device.get("name", ""))
        return device

    def _open_at(self, rate: int, channels: int) -> None:
        super()._open_at(rate, channels)
        machine = identify(self.device)
        self.sent = channels
        if machine is None:
            return
        info(f"{machine.label}: {channels} of {machine.inputs} channels from '{self.device}'.")
        if self.partial:
            warning(
                f"{machine.label} sends {channels} of its {machine.inputs} channels, so some are silent. "
                "Set USB CONFIG to OVERBRIDGE on the machine, and turn all channels on in Overbridge's control panel."
            )

    def _fit(self, block: np.ndarray) -> np.ndarray:
        """*block* with silence for the channels that are not sent."""
        out = np.zeros((len(block), self.timeline.channels), np.float32)
        both = min(block.shape[1], self.timeline.channels)
        out[:, :both] = block[:, :both]
        return out


def get_machine_label(pattern: str) -> str:
    return next(machine.label for machine in MACHINES if machine.pattern == pattern)
