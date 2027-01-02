"""MIDI: controllers that move values and run actions, and gear whose clock and patterns the show follows.

The methods are ``midi.list``, ``midi.inputs``, ``midi.learn``, ``midi.cancel`` and ``midi.unmap``. The clock goes to
``runner.gear``, and a program change to the scene that asks for that pattern.
"""

from __future__ import annotations

from concurrent.futures import Future
from time import perf_counter
from typing import TYPE_CHECKING, Any

from oblique.control.actions import action_names
from oblique.core.errors import ObliqueError
from oblique.core.logger import error, info
from oblique.core.midi_mapper import LEARN_SECONDS, MidiMapper, check_range
from oblique.core.scenes import pattern_name
from oblique.inputs.midi.core.midi_clock import MidiClock
from oblique.inputs.midi.core.midi_ports import MidiPorts

if TYPE_CHECKING:
    from oblique.control.show import Show
    from oblique.core.reload import ReloadEvent

FILE_NAME = "midi.json"  # beside the patch


def install(show: Show) -> None:
    mapper = show.midi
    mapper.load(show.loaded.file.with_name(FILE_NAME))
    ports = MidiPorts(show.midi_wanted)
    ports.open()
    ports.watch()
    mapper.set_input(_Gear(show, mapper, ports))

    def poll(dt: float) -> None:
        mapper.poll(dt if show.runner.hold is None else None)  # no time passes: knobs move their values at once

    show.on_frame(poll)
    show.on_close(ports.close)

    def publish() -> None:
        show.server.set_status(
            "midi",
            {
                "state": ports.state,
                "devices": ports.devices,
                "lost": ports.lost,
                "learning": mapper.learning,
                "outcome": mapper.outcome,
            },
        )

    published = ports.version

    def publish_device_changes(dt: float) -> None:
        nonlocal published
        if ports.version != published:
            published = ports.version
            publish()

    mapper.listeners.append(publish)
    publish()
    show.on_frame(publish_device_changes)

    _follow_reloads(show, mapper)
    _register_methods(show, mapper, ports)
    _register_inputs(show, ports)


class _Gear:
    """Passes the messages of *ports* on to the mapper, and follows the clock and patterns among them."""

    def __init__(self, show: Show, mapper: MidiMapper, ports: MidiPorts) -> None:
        self._show, self._ports = show, ports
        self._clock = MidiClock()
        self._pattern: str | None = None
        self._bpm: float | None = None  # as reported
        mapper.on_program = self._change_pattern

    def read(self) -> list[tuple[str, Any]]:
        messages = self._ports.read()
        runner, now = self._show.runner, perf_counter()
        self._clock.update(messages, now)
        runner.gear = self._clock.read(now + runner.av_offset)
        self._report()
        return messages

    def _change_pattern(self, device: str | None, program: int) -> None:
        # Another device's program change says nothing about the pattern that is playing.
        if self._clock.device not in (None, device):
            return
        runner = self._show.runner
        self._pattern = pattern_name(program)
        for name, scene in (runner.patch.scenes or {}).items():
            if program in scene.programs:
                info(f"Pattern {self._pattern}: scene '{name}'")
                try:
                    runner.go(name)
                except ObliqueError as exc:
                    error(f"Pattern {self._pattern}: {exc}")
        self._report()

    def _report(self) -> None:
        gear, status = self._show.runner.gear, None
        if gear is not None:
            if self._bpm is None or abs(gear.bpm - self._bpm) > 0.15:  # not every wobble
                self._bpm = round(gear.bpm, 1)
        if gear is not None or self._pattern is not None:
            status = {
                "device": self._clock.device,
                "bpm": self._bpm,
                "playing": gear is not None and gear.playing,
                "synced": gear is not None and gear.synced,
                "pattern": self._pattern,
            }
        self._show.server.set_status("gear", status)


def _follow_reloads(show: Show, mapper: MidiMapper) -> None:
    """A new patch's ``midi_map()`` calls replace those of the one before."""
    shown = show.reloader.patch

    def on_reload(event: ReloadEvent) -> None:
        nonlocal shown
        if event.kind == "reload_started":
            mapper.new_patch_coming()
        elif event.kind == "reload_ok" and show.reloader.patch is not shown:  # not for shaders alone
            shown = show.reloader.patch
            mapper.forget_old_defaults()

    show.reloader.listeners.append(on_reload)


def _register_methods(show: Show, mapper: MidiMapper, ports: MidiPorts) -> None:
    def midi_list() -> dict[str, Any]:
        return {
            "devices": ports.devices,
            "mappings": [{**binding.to_dict(), "source": source} for source, binding in mapper.bindings()],
            "learning": mapper.learning,
            "actions": action_names(),
        }

    def midi_learn(
        key: str | None = None,
        action: str | None = None,
        args: dict | None = None,
        min: float | None = None,
        max: float | None = None,
        pickup: bool = True,
    ) -> dict[str, Any]:
        _check_target(key, action, args)
        if key is not None:
            show.store.entry(key)  # PARAM_UNKNOWN for one the patch lacks
        elif action not in action_names():
            known = ", ".join(action_names()) or "none"
            raise ObliqueError("USAGE_ERROR", f"No action is called '{action}'.", f"The actions: {known}.")
        try:
            low, high = check_range("min", min), check_range("max", max)
        except ValueError as exc:
            raise ObliqueError("USAGE_ERROR", f"{exc}.") from exc
        if not isinstance(pickup, bool):
            raise ObliqueError("USAGE_ERROR", "pickup must be true or false.")
        mapper.learn(key, action=action, args=args, min=low, max=high, pickup=pickup)
        return {"learning": mapper.learning, "timeout_s": LEARN_SECONDS}

    def midi_unmap(key: str | None = None, action: str | None = None, args: dict | None = None) -> dict[str, Any]:
        _check_target(key, action, args)
        return {"removed": mapper.remove(key, action, args)}

    show.server.register("midi.list", midi_list)
    show.server.register("midi.learn", midi_learn)
    show.server.register("midi.cancel", lambda: {"cancelled": mapper.cancel()})
    show.server.register("midi.unmap", midi_unmap)


def _register_inputs(show: Show, ports: MidiPorts) -> None:
    def midi_inputs(wanted: str | None = None) -> Future:
        if wanted is not None and (not isinstance(wanted, str) or not wanted.strip()):
            raise ObliqueError("USAGE_ERROR", "wanted must be all, none or part of an input's name.")

        def choose() -> dict[str, Any]:
            if wanted is not None:
                ports.listen_to(wanted)
            return {"wanted": ports.wanted, "available": ports.available()}

        return show.server.defer(choose)  # the system may take its time

    show.server.register("midi.inputs", midi_inputs)


def _check_target(key: Any, action: Any, args: Any) -> None:
    hint = 'Give key=grade.exposure, or action=scene.go args=\'{"name": "drop"}\'.'
    if (key is None) == (action is None) or not isinstance(key if action is None else action, str):
        raise ObliqueError("USAGE_ERROR", "Give one of key and action, as text.", hint)
    if args is not None and (action is None or not isinstance(args, dict)):
        raise ObliqueError("USAGE_ERROR", "args is an object of arguments, and goes with action.", hint)
