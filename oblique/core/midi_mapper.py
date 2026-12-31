"""MIDI knobs that move values of the :class:`ParamStore`, and notes and program changes that run actions.

A *mapping* binds one control, ``(device, channel, cc, note or program)``, to a value's key or to an action of
:mod:`oblique.control.actions`. The patch's ``midi_map()`` calls are defaults, for any device and
channel. What is learned is kept in ``midi.json`` beside the patch, which overrides them::

    {"version": 1,
     "mappings": [
       {"device": "Launch Control", "channel": 0, "cc": 13, "key": "grade.exposure",
        "min": null, "max": null, "pickup": true},
       {"device": "Launch Control", "channel": 9, "note": 36, "action": "blackout", "args": {}}],
     "unmapped": [{"cc": 20, "key": "grade.exposure"}]}

Channels count from 0. ``device`` or ``channel`` null stands for any, ``min`` or ``max`` null for
that end of the value's range. ``unmapped`` lists defaults of the patch that were removed.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from oblique.control.actions import run_action
from oblique.core.logger import error, info, warning
from oblique.core.param_store import ParamStore

SLEW_SECONDS = 0.03  # to hide the 7-bit steps
LEARN_SECONDS = 10.0
_RECENT, _REMEMBERED = 12, 48  # controls: shown without a mapping, and kept in all
_PRESSED = 64  # a controller value from here on is a pressed button


@dataclass(frozen=True)
class Control:
    """A knob or a key: what a message has to match. ``None`` matches any device or channel."""

    device: Optional[str]
    channel: Optional[int]
    kind: str  # "cc", "note" or "program"
    number: int

    def matches(self, device: Optional[str], channel: int, kind: str, number: int) -> bool:
        return (
            (self.kind, self.number) == (kind, number)
            and self.device in (None, device)
            and self.channel in (None, channel)
        )


@dataclass
class Binding:
    """What one control does: it moves the value *key*, or runs *action* with *args*."""

    control: Control
    key: Optional[str] = None
    action: Optional[str] = None
    args: dict[str, Any] = field(default_factory=dict)
    min: Optional[float] = None
    max: Optional[float] = None
    pickup: bool = True
    # While it runs:
    position: Optional[float] = None  # of the knob, in the value's units, or the last number of a button
    engaged: bool = False  # it has picked the value up

    def same_target(self, key: Optional[str], action: Optional[str], args: Optional[dict[str, Any]]) -> bool:
        """Whether it does this. *args* ``None`` stands for any."""
        if key is not None:
            return self.key == key
        return self.action == action and (args is None or self.args == args)

    def to_dict(self) -> dict[str, Any]:
        control = self.control
        entry: dict[str, Any] = {"device": control.device, "channel": control.channel, control.kind: control.number}
        if self.key is not None:
            return {**entry, "key": self.key, "min": self.min, "max": self.max, "pickup": self.pickup}
        return {**entry, "action": self.action, "args": dict(self.args)}

    @classmethod
    def from_dict(cls, entry: dict[str, Any]) -> Binding:
        kind = next((kind for kind in ("cc", "program") if kind in entry), "note")
        device, channel = entry.get("device"), entry.get("channel")
        control = Control(
            None if device is None else str(device), None if channel is None else int(channel), kind, int(entry[kind])
        )
        key, action = entry.get("key"), entry.get("action")
        if (key is None) == (action is None) or (key is not None and kind != "cc"):
            raise ValueError("it needs either a 'key' with a 'cc', or an 'action'")
        low, high = (None if entry.get(end) is None else float(entry[end]) for end in ("min", "max"))
        return cls(control, key, action, dict(entry.get("args") or {}), low, high, bool(entry.get("pickup", True)))


@dataclass
class _Learning:
    key: Optional[str]
    action: Optional[str]
    args: dict[str, Any]
    min: Optional[float]
    max: Optional[float]
    pickup: bool
    deadline: float

    def target(self) -> dict[str, Any]:
        return {"key": self.key} if self.key is not None else {"action": self.action, "args": self.args}


class MidiMapper:
    """
    Applies MIDI messages to *store*.

    With *pickup*, a knob takes effect only once it reaches or passes the value, so that the value
    never jumps; it lets go again when something else sets the value. Call :meth:`poll` once per
    frame. *now* is real time in seconds, for the time that :meth:`learn` waits.
    """

    def __init__(self, store: ParamStore, *, now: Callable[[], float] = time.monotonic) -> None:
        self._store = store
        self._now = now
        self._midi_input: Optional[Any] = None
        self._file: dict[Control, Binding] = {}
        self._defaults: dict[Control, Binding] = {}
        self._removed: set[tuple[int, str]] = set()  # defaults of the patch, as (cc, key)
        self._path: Optional[Path] = None
        self._writable = True
        self._learning: Optional[_Learning] = None
        self._slews: dict[str, list[float]] = {}  # key: start, target, seconds passed
        self._writing = False
        self._generation = 0
        self._made_in: dict[Control, int] = {}
        self._seen: dict[tuple[Optional[str], int, str, int], tuple[int, float]] = {}  # last value and when
        self.listeners: list[Callable[[], None]] = []  # told when a learn starts or ends
        self.outcome: Optional[dict[str, Any]] = None  # of the last learn
        # Called with the device and number of a program change that nothing is mapped to
        self.on_program: Optional[Callable[[Optional[str], int], None]] = None
        store.watch(self._on_set)

    def set_input(self, midi_input: object) -> None:
        """Attach what has ``read()``: messages, or ``(device, message)`` pairs as of ``MidiPorts``."""
        self._midi_input = midi_input

    # -- Mappings -------------------------------------------------------------

    def map(self, cc: int, param_key: str) -> None:
        """A default of the patch: the knob *cc*, on any device and channel, moves *param_key*."""
        control = Control(None, None, "cc", cc)
        self._made_in[control] = self._generation
        known = self._defaults.get(control)
        if known is None or known.key != param_key:
            self._defaults[control] = Binding(control, param_key)
            info(f"MIDI CC {cc} → {param_key}")

    def unmap(self, cc: int) -> None:
        """Drop what the knob *cc* does, on every device, without writing the file."""
        for table in (self._defaults, self._file):
            for control in [c for c in table if (c.kind, c.number) == ("cc", cc)]:
                del table[control]

    def bindings(self) -> list[tuple[str, Binding]]:
        """The mappings in effect, each with where it is from: ``file`` or ``patch``.

        A default gives way to a mapping of the file for the same value.
        """
        learned = {binding.key for binding in self._file.values()}
        defaults = [
            ("patch", binding)
            for binding in self._defaults.values()
            if binding.key not in learned and (binding.control.number, binding.key) not in self._removed
        ]
        return [("file", binding) for binding in self._file.values()] + defaults

    def controls(self) -> list[dict[str, Any]]:
        """Every mapped control, and those without a mapping that moved last, with what they do.

        ``value`` is the last one received, 0 to 127, and ``age`` the seconds since then; both are ``None``
        for a control that has not moved.
        """
        now, moved, free = self._now(), {}, []
        for place, (value, at) in self._seen.items():
            device, channel, kind, number = place
            binding = self._find(*place)
            told = {"device": device, "channel": channel, kind: number, "value": value, "age": round(now - at, 2)}
            if binding is None:
                free.append(told)
            elif id(binding) not in moved or moved[id(binding)]["age"] > told["age"]:
                moved[id(binding)] = told
        still = {"value": None, "age": None}
        mapped = [{**binding.to_dict(), **(moved.get(id(binding)) or still)} for _, binding in self.bindings()]
        free = sorted(free, key=lambda control: control["age"])[:_RECENT]
        return mapped + sorted(free, key=str)  # so that they keep their places

    def _notice(self, place: tuple[Optional[str], int, str, int], value: int) -> None:
        self._seen.pop(place, None)
        self._seen[place] = value, self._now()
        if len(self._seen) > _REMEMBERED:
            del self._seen[next(iter(self._seen))]

    @property
    def mappings(self) -> dict[int, str]:
        """The knobs that move values, as ``{cc: key}``."""
        return {b.control.number: b.key for _, b in self.bindings() if b.key is not None}

    def remove(
        self, key: Optional[str] = None, action: Optional[str] = None, args: Optional[dict[str, Any]] = None
    ) -> int:
        """Drop the mappings of a value or an action, and write the file. Returns how many there were."""
        found = [b for _, b in self.bindings() if b.same_target(key, action, args)]
        self._file = {c: b for c, b in self._file.items() if not b.same_target(key, action, args)}
        if key is not None:
            self._removed.update((c.number, key) for c, b in self._defaults.items() if b.key == key)
            self._slews.pop(key, None)
        if found:
            self.save()
        return len(found)

    # -- Patch reloads --------------------------------------------------------

    def new_patch_coming(self) -> None:
        """The patch is about to be built again, and will call :meth:`map` again."""
        self._generation += 1

    def forget_old_defaults(self) -> None:
        """The new patch is shown: drop the defaults that it did not ask for."""
        self._defaults = {c: b for c, b in self._defaults.items() if self._made_in[c] == self._generation}

    # -- Learning -------------------------------------------------------------

    def learn(
        self,
        param_key: Optional[str] = None,
        *,
        action: Optional[str] = None,
        args: Optional[dict[str, Any]] = None,
        min: Optional[float] = None,
        max: Optional[float] = None,
        pickup: bool = True,
    ) -> None:
        """Bind the next control moved within 10 seconds to *param_key* or to *action*.

        A value takes a controller (CC). An action takes a note, a program change, or a CC used as a button.
        """
        deadline = self._now() + LEARN_SECONDS
        self._learning = _Learning(param_key, action, dict(args or {}), min, max, pickup, deadline)
        info(f"MIDI learn armed for {param_key or action} — move a control...")
        self._tell()

    def cancel(self) -> bool:
        """Stop waiting for a control. Whether something was being learned."""
        if self._learning is None:
            return False
        self.outcome = {"result": "cancelled", **self._learning.target()}
        self._learning = None
        self._tell()
        return True

    @property
    def learning(self) -> Optional[dict[str, Any]]:
        """What the next control is bound to, ``None`` if nothing is being learned."""
        return None if self._learning is None else self._learning.target()

    def _bind(self, control: Control) -> Binding:
        assert self._learning is not None
        learning, self._learning = self._learning, None
        binding = Binding(
            control,
            learning.key,
            learning.action,
            learning.args,
            learning.min,
            learning.max,
            learning.pickup,
        )
        # One control per target: the old one of this target makes way.
        args = None if learning.key is not None else learning.args
        self._file = {c: b for c, b in self._file.items() if not b.same_target(learning.key, learning.action, args)}
        self._file[control] = binding
        info(f"MIDI learned: {control.device} channel {control.channel} {control.kind} {control.number}")
        self.save()
        self.outcome = {"result": "learned", "mapping": binding.to_dict()}
        self._tell()
        return binding

    def _tell(self) -> None:
        for listener in self.listeners:
            listener()

    # -- Every frame ----------------------------------------------------------

    def poll(self, dt: Optional[float] = None) -> None:
        """Apply the messages that came, and let *dt* seconds of slew pass. Without *dt*, values jump there."""
        if self._learning is not None and self._now() > self._learning.deadline:
            info(f"MIDI learn timed out: no control was moved in {LEARN_SECONDS:g} seconds")
            self.outcome = {"result": "timeout", **self._learning.target()}
            self._learning = None
            self._tell()
        if self._midi_input is not None:
            for item in self._midi_input.read():
                device, message = item if isinstance(item, tuple) else (None, item)
                self._receive(device, message)
        self._slew(dt)

    def _receive(self, device: Optional[str], message: Any) -> None:
        kind = getattr(message, "type", None)
        if kind == "control_change":
            kind, number, value = "cc", message.control, message.value
        elif kind in ("note_on", "note_off"):
            value = message.velocity if kind == "note_on" else 0
            kind, number = "note", message.note
        elif kind == "program_change":
            kind, number, value = "program", message.program, 127
        else:
            return
        channel = message.channel
        self._notice((device, channel, kind, number), value)
        if self._learning is not None and self._teaches(self._learning, kind, value):
            binding = self._bind(Control(device, channel, kind, number))
            if binding.action is not None:
                binding.position = float(value)  # this press taught it, and does not run it
                return

        binding = self._find(device, channel, kind, number)
        if binding is None:
            if kind == "program" and self.on_program is not None:
                self.on_program(device, number)
            return
        if binding.action is not None:
            self._press(binding, value)
        else:
            self._turn(binding, value)

    @staticmethod
    def _teaches(learning: _Learning, kind: str, value: int) -> bool:
        """Whether a message is the move that *learning* waits for."""
        if learning.key is not None:
            return kind == "cc"
        return value > 0 if kind != "cc" else value >= _PRESSED

    def _find(self, device: Optional[str], channel: int, kind: str, number: int) -> Optional[Binding]:
        """The mapping of a message: one of the file before a default, and the most exact one."""
        found = [(s, b) for s, b in self.bindings() if b.control.matches(device, channel, kind, number)]
        if not found:
            return None

        def rank(item: tuple[str, Binding]) -> tuple[bool, bool, bool]:
            source, binding = item
            return source == "file", binding.control.device is not None, binding.control.channel is not None

        return max(found, key=rank)[1]

    def _press(self, binding: Binding, value: int) -> None:
        if binding.control.kind != "cc":
            pressed = value > 0
        else:
            pressed = value >= _PRESSED and (binding.position or 0) < _PRESSED
        binding.position = float(value)
        if not pressed:
            return
        try:
            run_action(binding.action, **binding.args)
        except Exception as exc:
            error(f"The action '{binding.action}' failed: {type(exc).__name__}: {exc}")

    def _turn(self, binding: Binding, raw: int) -> None:
        if binding.key not in self._store:
            return
        entry = self._store.entry(binding.key)
        low = entry.min if binding.min is None else binding.min
        high = entry.max if binding.max is None else binding.max
        position = low + raw / 127.0 * (high - low)
        before, binding.position = binding.position, position
        if binding.pickup and not binding.engaged:
            # A value outside the knob's range is picked up at that end.
            value = max(min(low, high), min(max(low, high), entry.value))
            step = abs(high - low) / 127.0
            ends = (position, position if before is None else before)
            if not min(ends) - step <= value <= max(ends) + step:
                return
        for _, other in self.bindings():
            if other.key == binding.key:
                other.engaged = False  # another knob of this value has to pick it up again
        binding.engaged = True
        self._slews[binding.key] = [entry.value, position, 0.0]

    def _slew(self, dt: Optional[float]) -> None:
        for key, slew in list(self._slews.items()):
            if key not in self._store:
                del self._slews[key]
                continue
            start, target, passed = slew
            slew[2] = passed = SLEW_SECONDS if dt is None else passed + dt
            share = min(1.0, passed / SLEW_SECONDS)
            if share >= 1.0:
                del self._slews[key]
            elif share <= 0.0:
                continue
            self._writing = True
            try:
                self._store.set(key, target if share >= 1.0 else start + (target - start) * share)
            finally:
                self._writing = False

    def _on_set(self, key: str, value: float) -> None:
        """Something else set the value: stop moving it, and pick it up anew."""
        if self._writing:
            return
        self._slews.pop(key, None)
        for _, binding in self.bindings():
            if binding.key == key:
                binding.engaged = False

    # -- The file -------------------------------------------------------------

    def load(self, path: str | Path) -> None:
        """Read the mappings of *path*, if it exists, and write there from now on.

        A file that cannot be read as it is stays untouched: nothing is written over it.
        """
        self._path, self._writable = Path(path), True
        self._file, self._removed = {}, set()
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            self._refuse(str(exc))
            return
        if not isinstance(data, dict) or data.get("version") != 1:
            self._refuse("it is not a version 1 mapping file")
            return
        try:
            for entry in data.get("mappings", []):
                binding = Binding.from_dict(entry)
                self._file[binding.control] = binding
            self._removed = {(int(entry["cc"]), str(entry["key"])) for entry in data.get("unmapped", [])}
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            self._refuse(f"an entry is wrong: {type(exc).__name__}: {exc}")

    def _refuse(self, why: str) -> None:
        self._writable = False
        warning(f"'{self._path}' is left as it is, and changes to the MIDI mappings are not saved: {why}")

    def save(self) -> None:
        """Write the file that :meth:`load` named, if any."""
        if self._path is None or not self._writable:
            return
        data = {
            "version": 1,
            "mappings": [binding.to_dict() for binding in self._file.values()],
            "unmapped": [{"cc": cc, "key": key} for cc, key in sorted(self._removed)],
        }
        temporary = self._path.with_name(f".{self._path.name}.{os.getpid()}")
        try:
            temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            os.replace(temporary, self._path)
        except (OSError, ValueError) as exc:
            warning(f"The MIDI mappings cannot be saved to '{self._path}': {exc}")


def check_range(name: str, value: Any) -> Optional[float]:
    """*value* as the end of a mapping's range, ``None`` for the value's own."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a number, got {value!r}")
    return float(value)
