"""Sets of values saved under a name, in ``presets/<name>.json`` beside the patch file.

::

    {"version": 1, "patch": "patch.py", "created": "2026-05-01T20:15:00+00:00", "slot": null,
     "values": {"grade.exposure": 1.4}, "untouched": []}

``values`` holds what a load sets. :func:`save_preset` writes every value of the patch, and lists in
``untouched`` the keys that nothing had set: a load leaves such a key to the patch for as long as
nothing has set it, so that a value the patch animates by itself is not frozen. A file written by
hand needs ``values`` alone, and each of them is set, as ``--set`` does.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError
from oblique.core.logger import warning

if TYPE_CHECKING:
    from oblique.control.ramps import Ramps
    from oblique.core.param_store import ParamStore

PRESET_VERSION = 1
PRESET_DIR = "presets"
SLOTS = range(1, 10)

_NAME = re.compile(r"(?!\.)[^/\\\x00-\x1f\x7f]{1,100}")


_STAGE_LEVEL = "master.level"


@dataclass
class Preset:
    """What one preset file holds, and where it is."""

    name: str
    path: Path
    values: dict[str, float]
    patch: str | None = None  # file name of the patch that saved it
    created: str = ""
    slot: int | None = None
    untouched: frozenset[str] = field(default_factory=frozenset)


@dataclass
class PresetLoad:
    """What :func:`load_preset` did."""

    name: str
    unknown: list[str]  # keys of the preset that the patch lacks; they are skipped


def preset_path(patch_file: str | Path, name: str) -> Path:
    """Where the preset *name* of the patch in *patch_file* is, or would be."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        hint = "A name has up to 100 characters, no slash, and does not start with a dot."
        raise ObliqueError("PRESET_INVALID", f"{name!r} cannot name a preset.", hint)
    return Path(patch_file).parent / PRESET_DIR / f"{name}.json"


def read_preset(patch_file: str | Path, name: str) -> Preset:
    """The preset *name*. Raises :class:`~oblique.core.errors.ObliqueError` if it is missing or broken."""
    path = preset_path(patch_file, name)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        names = sorted(found.stem for found in path.parent.glob("*.json"))
        hint = f"There are: {', '.join(names)}." if names else f"{path.parent} has no presets."
        raise ObliqueError("PRESET_NOT_FOUND", f"No preset is called '{name}'.", hint, path) from exc
    except (OSError, UnicodeError) as exc:
        raise _invalid(path, f"cannot be read: {exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise _invalid(path, f"is not JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != PRESET_VERSION:
        raise _invalid(path, f"is not a preset of version {PRESET_VERSION}")
    values, slot, untouched = data.get("values"), data.get("slot"), data.get("untouched", [])
    if not isinstance(values, dict) or not all(
        isinstance(value, (int, float)) and math.isfinite(value) for value in values.values()
    ):
        raise _invalid(path, "needs 'values', an object of key and number")
    if slot is not None and slot not in SLOTS:
        raise _invalid(path, "has a slot that is not from 1 to 9")
    if not isinstance(untouched, list) or not all(isinstance(key, str) for key in untouched):
        raise _invalid(path, "has an 'untouched' that is not a list of keys")
    return Preset(
        name,
        path,
        {key: float(value) for key, value in values.items()},
        data.get("patch"),
        str(data.get("created", "")),
        slot,
        frozenset(untouched),
    )


def list_presets(patch_file: str | Path) -> list[Preset]:
    """The presets of this patch, by slot and then by name. A broken file is logged and left out."""
    patch_name = Path(patch_file).name
    found = []
    for path in (Path(patch_file).parent / PRESET_DIR).glob("*.json"):
        try:
            preset = read_preset(patch_file, path.stem)
        except ObliqueError as exc:
            warning(exc.message)
            continue
        if preset.patch in (None, patch_name):
            found.append(preset)
    return sorted(found, key=lambda preset: (preset.slot or len(SLOTS) + 1, preset.name))


def save_preset(patch_file: str | Path, name: str, store: ParamStore, slot: int | None = None) -> Preset:
    """Save every value of *store* as the preset *name*, replacing one of that name.

    With *slot*, from 1 to 9, the preset takes that slot from any other preset of the patch.
    Without it, a preset that is replaced keeps its slot.
    """
    path = preset_path(patch_file, name)
    patch_name = Path(patch_file).name
    if slot is not None and (isinstance(slot, bool) or slot not in SLOTS):
        raise ObliqueError("PRESET_INVALID", f"A slot is a number from 1 to 9, got {slot!r}.")
    if path.exists():
        earlier = read_preset(patch_file, name)
        if earlier.patch not in (None, patch_name):
            message = f"The preset '{name}' belongs to {earlier.patch}, which shares this folder."
            raise ObliqueError("PRESET_INVALID", message, "Choose another name.", path)
        slot = earlier.slot if slot is None else int(slot)
    # The output level belongs to the night, not to a look, and offline renders have no such value.
    entries = [entry for entry in store.all_entries() if entry.key != _STAGE_LEVEL and math.isfinite(entry.value)]
    preset = Preset(
        name,
        path,
        {entry.key: entry.value for entry in entries},
        patch_name,
        datetime.now(timezone.utc).isoformat(timespec="seconds"),
        None if slot is None else int(slot),
        frozenset(entry.key for entry in entries if not entry.overridden),
    )
    others = [other for other in list_presets(patch_file) if other.name != name]
    _write(preset)
    for other in others:
        if preset.slot is not None and other.slot == preset.slot:
            other.slot = None
            _write(other)
    return preset


def load_preset(
    patch_file: str | Path,
    name: str,
    store: ParamStore,
    *,
    ramps: Ramps | None = None,
    morph_s: float = 0.0,
) -> PresetLoad:
    """Set the values of the preset *name* in *store*.

    Ranges are widened for the numbers, but counts are moved into theirs. Keys the patch lacks are
    skipped and returned. With *ramps* (of the same store) every value moves there linearly over
    *morph_s* seconds of the time that
    :meth:`~oblique.control.ramps.Ramps.advance` is given, from where it is now; whole numbers and
    switches change halfway. Without *ramps* the values are set at once.
    """
    if morph_s > 0 and ramps is None:
        raise ValueError("A morph needs ramps.")
    preset = read_preset(patch_file, name)
    targets: dict[str, float] = {}
    unknown = []
    for key, value in preset.values.items():
        if key not in store:
            unknown.append(key)
            continue
        moving = ramps is not None and key in ramps
        if key in preset.untouched and not store.entry(key).overridden and not moving:
            continue  # the patch's own still, as when the preset was saved
        targets[key] = value
    store.make_room(targets)
    if ramps is None:
        for key, value in targets.items():
            store.set(key, value)
    else:
        ramps.start(targets, morph_s)
    return PresetLoad(name, unknown)


def unknown_keys_warning(done: PresetLoad) -> ObliqueError:
    """What to report when *done* skipped keys."""
    message = f"The preset '{done.name}' has keys that the patch lacks: {', '.join(done.unknown)}."
    hint = "They are skipped. Save the preset again to drop them."
    return ObliqueError("PARAM_UNKNOWN", message, hint, details={"unknown": done.unknown})


def _write(preset: Preset) -> None:
    data: dict[str, Any] = {
        "version": PRESET_VERSION,
        "patch": preset.patch,
        "created": preset.created,
        "slot": preset.slot,
        "values": preset.values,
        "untouched": sorted(preset.untouched),
    }
    partial = preset.path.with_name(f".{preset.path.name}.partial")
    try:
        preset.path.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(partial, preset.path)
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot write '{preset.path}': {exc}", "Check the folder.") from exc


def _invalid(path: Path, what: str) -> ObliqueError:
    return ObliqueError("PRESET_INVALID", f"The preset '{path}' {what}.", "See docs/control-protocol.md.", path)
