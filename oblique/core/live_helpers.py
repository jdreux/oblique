"""REPL helper functions for live performance.

These are injected into the REPL namespace so the performer can type
``controls(cube)`` or ``midi_learn("Tesseract.speed")`` interactively.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from oblique.core.logger import info as _log_info
from oblique.core.param_store import ParamStore

if TYPE_CHECKING:
    from oblique.core.midi_mapper import MidiMapper
    from oblique.modules.core.base_av_module import BaseAVModule


def show_controls(store: ParamStore, *modules: "BaseAVModule", group: Optional[str] = None) -> None:
    """Show the values of *modules* in the control panel. *group* is the heading for a single module."""
    for module in modules:
        store.show(module, group if len(modules) == 1 else None)


def make_controls_fn(
    store: ParamStore,
    control_window: Optional[Any],
) -> callable:
    """Build the ``controls(module, group=...)`` helper for the REPL."""

    def controls(*modules: "BaseAVModule", group: Optional[str] = None) -> None:
        show_controls(store, *modules, group=group)
        if control_window is not None:
            control_window.mark_dirty()
        count = sum(entry.shown for entry in store.all_entries())
        _log_info(f"[controls] {count} params shown — sliders updated")

    return controls


def make_slider_fn(
    store: ParamStore,
    control_window: Optional[Any],
) -> callable:
    """Build the ``slider(name, min, max, default, group)`` helper."""

    def slider(
        name: str,
        min: float = 0.0,
        max: float = 1.0,
        default: float = 0.5,
        group: str = "custom",
    ) -> "ParamStore":
        store.register(name=name, group=group, default=default, min=min, max=max)
        if control_window is not None:
            control_window.mark_dirty()
        key = f"{group}.{name}"
        _log_info(f"[slider] {key} created — use store.bind('{key}') to wire it")
        return store

    return slider


def make_midi_learn_fn(mapper: "MidiMapper") -> callable:
    def midi_learn(param_key: str) -> None:
        mapper.learn(param_key)

    return midi_learn


def make_midi_map_fn(mapper: "MidiMapper") -> callable:
    def midi_map(cc: int, param_key: str) -> None:
        mapper.map(cc, param_key)

    return midi_map


def make_set_scene_fn(engine_ref: list) -> callable:
    """Build ``set_scene(module)`` — hot-swaps the active scene."""

    def set_scene(module: "BaseAVModule") -> None:
        engine = engine_ref[0]
        # Replace the tick callback with one that always returns this module
        original_patch = engine.patch
        original_patch._override_scene = module
        print("[set_scene] Scene swapped — next frame will render the new module")

    return set_scene
