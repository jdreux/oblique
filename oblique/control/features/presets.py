"""Saving and loading presets: ``preset.list``, ``preset.save``, ``preset.load`` and its action."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from oblique.control.actions import register_action
from oblique.control.server import number
from oblique.core import presets
from oblique.core.logger import warning

if TYPE_CHECKING:
    from oblique.control.show import Show


def install(show: Show) -> None:
    patch_file = show.loaded.file  # a reload changes what is in the file, not where it is

    def list_all() -> list[dict[str, Any]]:
        return [
            {"name": preset.name, "slot": preset.slot, "created": preset.created, "path": preset.path}
            for preset in presets.list_presets(patch_file)
        ]

    def save(name: str, slot: int | None = None) -> dict[str, Any]:
        preset = presets.save_preset(patch_file, name, show.store, slot)
        return {"name": preset.name, "slot": preset.slot, "path": preset.path}

    def load(name: str, morph_s: float = 0.0) -> dict[str, Any]:
        morph_s = number("morph_s", morph_s, minimum=0.0)
        with show.server.tell_all():  # the client that asked does not know the values
            done = presets.load_preset(patch_file, name, show.store, ramps=show.server.ramps, morph_s=morph_s)
        if done.unknown:
            warning(presets.unknown_keys_warning(done).message)
        return {"name": done.name, "unknown": done.unknown}

    def action(preset: str, morph_s: float = 0.0) -> dict[str, Any]:
        return load(preset, morph_s)  # 'name' is taken by run_action itself

    show.server.register("preset.list", list_all)
    show.server.register("preset.save", save)
    show.server.register("preset.load", load)
    register_action("preset.load", action)
