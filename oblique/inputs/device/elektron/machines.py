"""The Elektron machines that send their tracks over USB, and what is on each of their channels.

The channels are those of the tables in appendix D of Elektron's Overbridge user manual of August 2026
(https://www.elektron.se/media/2026/08/Overbridge-User-Manual_260826.pdf). None of the tables has been
compared with a machine yet: a machine that has been is marked ``tested``.

The names are the same on every machine, so that a patch moves from one to another: ``main``, ``track 1``,
``bus 1``, ``external in``. ``label`` is what Elektron calls it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from oblique.core.errors import ObliqueError


@dataclass(frozen=True)
class Channel:
    """One sound of a machine: a track, a bus or its main mix, on one input or a pair."""

    name: str
    label: str  # in Elektron's manual
    inputs: tuple[int, ...]  # counted from 0; the manual counts from 1
    kind: str  # main, track, bus, fx or input
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Machine:
    """A machine, and how to know it by the name of its sound device."""

    name: str
    label: str
    pattern: str
    channels: tuple[Channel, ...]
    tested: bool = False  # whether the channels were heard on a machine

    @property
    def inputs(self) -> int:
        """How many inputs it has when it sends everything."""
        return 1 + max(index for channel in self.channels for index in channel.inputs)

    @property
    def main(self) -> Channel:
        return next(channel for channel in self.channels if channel.kind == "main")

    def find(self, name: str) -> Channel | None:
        """The channel of that name, in any of its spellings."""
        wanted = plain(name)
        return next((c for c in self.channels if wanted in map(plain, (c.name, c.label, *c.aliases))), None)


def plain(name: str) -> str:
    """*name* without what people spell differently: ``Track_01`` and ``track 1`` are the same."""
    text = re.sub(r"[\s_/\-]+", " ", name.lower()).strip()
    return re.sub(r"\b0+(\d)", r"\1", text)


def _table(*rows: tuple[str, str, str, int] | tuple[str, str, str, int, tuple[str, ...]], first: int = 1):
    """Channels in the order of the manual, each on the next *width* inputs."""
    channels, at = [], first - 1
    for name, label, kind, width, *aliases in rows:
        channels.append(Channel(name, label, tuple(range(at, at + width)), kind, *aliases))
        at += width
    return tuple(channels)


def _tracks(count: int, width: int, label: str = "AUDIO TRACK {}") -> Iterator[tuple[str, str, str, int]]:
    side = " L-R" if width == 2 else ""
    return ((f"track {n}", label.format(n) + side, "track", width) for n in range(1, count + 1))


_MAIN = ("main", "MAIN L-R", "main", 2)
_EXTERNAL = ("external in", "EXTERNAL IN L-R", "input", 2, ("input", "in"))
_SIXTEEN_STEREO = _table(
    _MAIN,
    *_tracks(16, 2),
    ("delay", "DELAY L-R", "fx", 2),
    ("reverb", "REVERB L-R", "fx", 2),
    ("chorus", "CHORUS L-R", "fx", 2),
    _EXTERNAL,
)
_FOUR_SYNTHS = _table(_MAIN, *_tracks(4, 1, "SYNTH TRACK {}"), _EXTERNAL)

MACHINES: tuple[Machine, ...] = (
    Machine(
        "tonverk",
        "Tonverk",
        r"tonverk",
        _table(
            ("main", "MIX L-R", "main", 2),
            *_tracks(8, 2),
            *((f"bus {n}", f"BUS TRACK {n} L-R", "bus", 2) for n in range(1, 5)),
            *((f"send fx {n}", f"SEND FX TRACK {n} L-R", "fx", 2, (f"fx {n}",)) for n in range(1, 4)),
            ("external in", "IN A/B", "input", 2, ("input", "in")),
            ("click", "CLICK/PREVIEW L-R", "input", 2, ("preview",)),
        ),
    ),
    Machine("digitakt 2", "Digitakt II", r"digitakt[\s_-]*(ii|2)\b", _SIXTEEN_STEREO),
    Machine("digitone 2", "Digitone II", r"digitone[\s_-]*(ii|2)\b", _SIXTEEN_STEREO),
    Machine(
        "syntakt",
        "Syntakt",
        r"syntakt",
        _table(
            _MAIN,
            *_tracks(12, 1),
            ("fx track", "FX TRACK L-R", "fx", 2, ("fx",)),
            ("delay/reverb", "DELAY/REVERB L-R", "fx", 2, ("delay", "reverb")),
            _EXTERNAL,
        ),
    ),
    Machine("digitakt", "Digitakt", r"digitakt(?![\s_-]*(ii|2)\b)", _table(_MAIN, *_tracks(8, 1), _EXTERNAL)),
    Machine("digitone", "Digitone / Digitone Keys", r"digitone(?![\s_-]*(ii|2)\b)", _FOUR_SYNTHS),
    Machine(
        "analog rytm",
        "Analog Rytm MKI/MKII",
        r"rytm",
        _table(
            _MAIN,
            ("bd", "BD TRACK 1", "track", 1, ("track 1", "kick")),
            ("sd", "SD TRACK 2", "track", 1, ("track 2", "snare")),
            ("rs/cp", "RS/CP TRACK 3/4", "track", 1, ("track 3", "track 4", "rs", "cp")),
            ("bt", "BT TRACK 5", "track", 1, ("track 5",)),
            ("lt", "LT TRACK 6", "track", 1, ("track 6",)),
            ("mt/ht", "MT/HT TRACK 7/8", "track", 1, ("track 7", "track 8", "mt", "ht")),
            ("ch/oh", "CH/OH TRACK 9/10", "track", 1, ("track 9", "track 10", "ch", "oh", "hat")),
            ("cy/cb", "CY/CB TRACK 11/12", "track", 1, ("track 11", "track 12", "cy", "cb")),
            ("external in", "EXTERNAL IN L-R (MKII)", "input", 2, ("input", "in")),
        ),
    ),
    Machine("analog four", "Analog Four MKI/MKII / Analog Keys", r"analog[\s_-]*(four|keys|4)", _FOUR_SYNTHS),
    Machine(
        "analog heat",
        "Analog Heat MKI/MKII/+FX",
        r"analog[\s_-]*heat",
        _table(
            ("main", "ANALOG IN L-R", "main", 2, ("analog in",)),
            ("fx send", "FX SEND L-R", "fx", 2),
        ),
    ),
)
MOST_INPUTS = max(machine.inputs for machine in MACHINES)


def identify(name: str) -> Machine | None:
    """The machine that *name*, typed or that of a sound device, stands for."""
    return next((machine for machine in MACHINES if re.search(machine.pattern, name, re.IGNORECASE)), None)


def get_machine(name: str) -> Machine:
    """Like :func:`identify`, with an error that lists the machines."""
    machine = identify(name)
    if machine is None:
        known = ", ".join(machine.name for machine in MACHINES)
        raise ObliqueError(
            "AUDIO_SOURCE_INVALID",
            f"No Elektron machine '{name}' that sends its tracks over USB is known.",
            f"Known: {known}. For anything else use audio_device_like('{name}').",
        )
    return machine


def with_inputs(count: int) -> Machine | None:
    """The first machine that sends *count* channels, to tell what a recording was made from."""
    return next((machine for machine in MACHINES if machine.inputs == count), None)


def unknown_channel(name: str, machines: Iterable[Machine]) -> ObliqueError:
    machines = tuple(machines)
    known = ", ".join(dict.fromkeys(channel.name for machine in machines for channel in machine.channels))
    owner = machines[0].label if len(machines) == 1 else "No Elektron machine"
    message = f"{owner} has no channel '{name}'." if len(machines) == 1 else f"{owner} has a channel '{name}'."
    return ObliqueError("AUDIO_SOURCE_INVALID", message, f"Its channels: {known}.")
