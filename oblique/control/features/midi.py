"""MIDI controllers that move values and run actions: ``midi.list``, ``midi.learn`` and ``midi.unmap``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from oblique.control.actions import action_names
from oblique.core.errors import ObliqueError
from oblique.core.midi_mapper import LEARN_SECONDS, MidiMapper, check_range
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
    mapper.set_input(ports)
    show.on_frame(mapper.poll)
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
    show.server.register("midi.unmap", midi_unmap)


def _check_target(key: Any, action: Any, args: Any) -> None:
    hint = 'Give key=grade.exposure, or action=scene.go args=\'{"name": "drop"}\'.'
    if (key is None) == (action is None) or not isinstance(key if action is None else action, str):
        raise ObliqueError("USAGE_ERROR", "Give one of key and action, as text.", hint)
    if args is not None and (action is None or not isinstance(args, dict)):
        raise ObliqueError("USAGE_ERROR", "args is an object of arguments, and goes with action.", hint)
