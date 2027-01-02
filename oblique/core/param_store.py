"""The values that can be set from outside a patch: by a slider, MIDI, ``--set`` or a preset.

:class:`ParamStore` sits between those and the render loop. Every module that is built while a store
is active registers its numeric fields under ``<module name>.<field>`` and reads them through
:meth:`~oblique.modules.core.base_av_module.BaseAVModule.value`, which lays the stored value over the
patch's own:

- A **fixed** field takes the stored value in place of the patch's.
- A field **bound** to a function or an operator keeps following it, multiplied by the stored value,
  which goes from 0 to 2 and is 1 at first.

A range is how far a dial turns, and the artist may go past it with :meth:`ParamStore.widen`. Counts
and switches stay inside theirs, as a shader may loop over a count or keep room for only so many.

Until a value is set, the patch's own is used untouched. Values are plain numbers, so reads and
writes need no lock.
"""

from __future__ import annotations

import difflib
import json
import math
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from oblique.core.errors import ObliqueError
from oblique.core.params import Kind, is_bound, numeric_fields

if TYPE_CHECKING:
    from oblique.modules.core.base_av_module import BaseAVModule

_WORD_START = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


@dataclass
class ParamEntry:
    """One value: what it is, and what it is set to."""

    key: str
    group: str  # heading in a control surface
    name: str  # name under that heading
    default: float  # what the patch gives, or 1 for a bound value
    min: float
    max: float
    kind: Kind = "float"
    bound: bool = False  # the patch computes it for every frame, and the entry scales it
    step: float | None = None
    unit: str = ""
    doc: str = ""
    module: str | None = None  # name of the module it belongs to, None for a slider of the patch
    shown: bool = True  # as a slider in a control surface
    value: float = field(init=False)
    overridden: bool = field(default=False, init=False)  # set from outside the patch
    widens: bool = False  # whether its range may be widened
    own_range: tuple[float, float] = field(init=False)  # as the patch or the module declares it

    def __post_init__(self) -> None:
        self.value = self.default
        self.own_range = self.min, self.max

    def widen(self, value: float) -> bool:
        """Make room for *value* in the range where that may be, and say whether the range changed."""
        if not self.widens or not math.isfinite(value) or self.min <= value <= self.max:
            return False
        self.min, self.max = min(self.min, float(value)), max(self.max, float(value))
        return True

    def set(self, value: float) -> None:
        """Set the value, moved into the range and to a whole number where one is needed."""
        value = max(self.min, min(self.max, float(value)))
        if self.kind == "bool" or (self.kind == "int" and not self.bound):
            value = float(round(value))
        self.value = value
        self.overridden = True

    def overlay(self, own: Any) -> Any:
        """The number to use where the patch gives *own*."""
        if not self.overridden:
            return own
        value = own * self.value if self.bound else self.value
        if self.kind == "float":
            return value
        return bool(round(value)) if self.kind == "bool" else round(value)

    def same_meaning(self, other: ParamEntry) -> bool:
        """Whether a value set on *other* means the same here."""
        return (self.kind, self.bound) == (other.kind, other.bound)


class ParamStore:
    """Every value of the running patch, by key."""

    def __init__(self) -> None:
        self._entries: dict[str, ParamEntry] = {}
        self._on_change: Optional[Callable[[str, float], None]] = None
        self._watchers: list[Callable[[str, float], None]] = []
        self.version = 0  # goes up when entries come, go or are described anew, not with their values
        self._names: set[str] = set()  # of the modules
        # While the patch is being built:
        self._building = False
        self._built: list[BaseAVModule] = []
        self._before: dict[str, ParamEntry] = {}  # the entries of the patch it replaces

    def register(
        self,
        name: str,
        *,
        group: str = "default",
        default: float = 0.0,
        min: float = 0.0,
        max: float = 1.0,
        description: str = "",
    ) -> None:
        """Add a value of the patch itself, under ``<group>.<name>``. Read it with :meth:`bind`."""
        key = f"{group}.{name}"
        entry = ParamEntry(key, group, name, default, min, max, doc=description)
        self._keep_value(entry, self._before.get(key))
        if _description(self._entries.get(key)) != _description(entry):
            self.version += 1
        self._entries[key] = entry

    # -- Modules --------------------------------------------------------------

    def add_module(self, module: BaseAVModule) -> None:
        """Register the numeric fields of *module*, and make its name unique with ``_2``, ``_3`` and so on."""
        base, count = module.name, 1
        while module.name in self._names:
            count += 1
            module.name = f"{base}_{count}"
        self._names.add(module.name)
        self._describe(module)
        if self._building:
            self._built.append(module)

    def forget_module(self, module: BaseAVModule) -> None:
        """Take *module* out again, so that another can have its name."""
        self._names.discard(module.name)
        self._built = [other for other in self._built if other is not module]
        for key in [key for key, entry in self._entries.items() if entry.module == module.name]:
            del self._entries[key]
        self.version += 1

    def _describe(self, module: BaseAVModule) -> None:
        """Make the entries of *module* from its params as they are now."""
        module.param_entries = {}
        self.version += 1
        for numeric in numeric_fields(module.params):
            own = getattr(module.params, numeric.name)
            if numeric.pair:
                parts = own if isinstance(own, (tuple, list)) else (own, own)
                names = (f"{numeric.name}.x", f"{numeric.name}.y")
            else:
                parts, names = (own,), (numeric.name,)
            if len(parts) != len(names) or not all(is_bound(part) or isinstance(part, (int, float)) for part in parts):
                continue  # such as None, or a value of the wrong type
            entries = []
            for name, part in zip(names, parts):
                bound = is_bound(part)
                default = 1.0 if bound else float(part)
                low, high = (0.0, 1.0 if numeric.kind == "bool" else 2.0) if bound else numeric.range_for(default)
                if not bound and math.isfinite(default):  # the patch itself may go past what the module declares
                    low, high = min(low, default), max(high, default)
                key = f"{module.name}.{name}"
                entry = ParamEntry(
                    key,
                    module.name,
                    name,
                    default,
                    low,
                    high,
                    numeric.kind,
                    bound,
                    None if bound else numeric.step,
                    "" if bound else numeric.unit,
                    numeric.doc,
                    module.name,
                    shown=False,
                    widens=numeric.kind == "float" or (numeric.kind == "int" and not bound and numeric.max is None),
                )
                self._keep_value(entry, self._before.get(key))
                known = self._entries.get(key)
                if known is not None and known.module == module.name:  # described before, in this build
                    entry.group, entry.shown = known.group, known.shown
                    self._keep_value(entry, known)
                self._entries[key] = entry
                entries.append(entry)
            module.param_entries[numeric.name] = tuple(entries)

    @staticmethod
    def _keep_value(entry: ParamEntry, earlier: ParamEntry | None) -> None:
        if earlier is None or not entry.same_meaning(earlier):
            return
        for end, own in zip((earlier.min, earlier.max), earlier.own_range):
            if end != own:
                entry.widen(end)
        if earlier.overridden:
            entry.set(earlier.value)

    def show(self, module: BaseAVModule, group: str | None = None) -> None:
        """Show the values of *module* as sliders in a control surface, under *group* or the module's name."""
        known = module.param_entries
        if known is None or any(self._entries.get(e.key) is not e for entries in known.values() for e in entries):
            self.add_module(module)  # it was built without a store, or with another one
        for entries in module.param_entries.values():
            for entry in entries:
                if not entry.shown or entry.group != (group or module.name):
                    self.version += 1
                entry.group = group or module.name
                entry.shown = True

    @contextmanager
    def rebuild(self, keep: bool = True) -> Iterator[None]:
        """Build a patch inside this block, in place of the one built before::

            with store.rebuild():
                patch = load_patch(ref, width, height).patch

        The store is active in the block. Names are given out afresh, values that were set are kept
        where the new patch has the same key, and sliders stay. If the block raises, everything is
        as it was before. That also happens at the end of a block with *keep* false, for a patch that
        is only tried.
        """
        entries, names = dict(self._entries), self._names
        self._before, self._names, self._building = entries, set(), True
        for key, entry in entries.items():
            if entry.module is not None:
                del self._entries[key]
        kept = False
        try:
            with use_store(self):
                yield
            for module in self._built:  # again, as the patch may have changed params after building the module
                self._describe(module)
            kept = keep
        finally:
            self.version += 1
            if not kept:
                self._entries.clear()
                self._entries.update(entries)
                self._names = names
            self._before, self._built, self._building = {}, [], False

    # -- Values ---------------------------------------------------------------

    def set(self, key: str, value: float) -> None:
        """Set a value, moved into its range. An unknown key is ignored; see :meth:`apply`."""
        if key in self._entries:
            entry = self._entries[key]
            entry.set(value)
            if self._on_change is not None:
                self._on_change(key, entry.value)
            for watcher in tuple(self._watchers):
                watcher(key, entry.value)

    def widen(self, key: str, to: float) -> ParamEntry:
        """Widen the range of a value until *to* is in it. :meth:`clear` takes that back.

        Raises :class:`~oblique.core.errors.ObliqueError` with ``PARAM_OUT_OF_RANGE`` for a count or a switch.
        """
        entry = self.entry(key)
        if not entry.widens and not entry.min <= to <= entry.max:
            message = f"'{key}' stays from {entry.min:g} to {entry.max:g}."
            hint = "Counts and switches keep their limits. Change the patch or its module to go past them."
            raise ObliqueError("PARAM_OUT_OF_RANGE", message, hint)
        self.make_room({key: to})
        return entry

    def make_room(self, values: Mapping[str, float]) -> None:
        """Widen the ranges for *values* that the artist had set before, as in a take, where that may be."""
        for key, value in values.items():
            if key in self._entries and self._entries[key].widen(value):
                self.version += 1

    def clear(self, key: str) -> None:
        """Take back what was set, so that the patch's own value and range count again."""
        entry = self.entry(key)
        if (entry.min, entry.max) != entry.own_range:
            entry.min, entry.max = entry.own_range
            self.version += 1
        if not entry.overridden:
            return
        entry.value, entry.overridden = entry.default, False
        if self._on_change is not None:
            self._on_change(key, entry.value)
        for watcher in tuple(self._watchers):
            watcher(key, entry.value)

    def watch(self, callback: Callable[[str, float], None]) -> Callable[[], None]:
        """Call *callback* with the key and value of every :meth:`set`. Returns a function that stops it."""
        self._watchers.append(callback)
        return lambda: self._watchers.remove(callback) if callback in self._watchers else None

    def apply(self, values: Mapping[str, float]) -> None:
        """Set several values, or none of them if a key is unknown or a number is out of range.

        Raises :class:`~oblique.core.errors.ObliqueError` with ``PARAM_UNKNOWN`` or ``PARAM_OUT_OF_RANGE``.
        """
        self.check(values)
        for key, value in values.items():
            self.set(key, value)

    def check(self, values: Mapping[str, float]) -> None:
        """Raise what :meth:`apply` would for *values*, and set nothing."""
        for key, value in values.items():
            self._check(key, value)

    def entry(self, key: str) -> ParamEntry:
        """The entry of *key*. Raises :class:`~oblique.core.errors.ObliqueError` with ``PARAM_UNKNOWN``."""
        entry = self._entries.get(key)
        if entry is None:
            closest = difflib.get_close_matches(key, self._entries, n=3, cutoff=0.0)
            hint = f"The closest are {', '.join(closest)}. " if closest else "This patch has no values to set. "
            hint += "'oblique params <patch>' lists them all."
            raise ObliqueError("PARAM_UNKNOWN", f"No value is called '{key}'.", hint, details={"closest": closest})
        return entry

    def _check(self, key: str, value: float) -> None:
        entry = self.entry(key)
        whole = entry.kind == "bool" and value not in (0, 1)
        if whole or not entry.min <= value <= entry.max:
            allowed = "0 or 1" if entry.kind == "bool" else f"from {entry.min:g} to {entry.max:g}"
            hint = f"Use {allowed}."
            if entry.bound:
                hint += " The patch computes this value for every frame, and the number multiplies it."
            message = f"'{key}' must be {allowed}, got {value:g}."
            raise ObliqueError(
                "PARAM_OUT_OF_RANGE", message, hint, details={"key": key, "min": entry.min, "max": entry.max}
            )

    def get(self, key: str) -> float:
        return self._entries[key].value

    def bind(self, key: str) -> Callable[[], float]:
        """Return a zero-alloc callable for use as a ParamFloat."""
        entries = self._entries
        return lambda: entries[key].value

    def groups(self) -> list[str]:
        seen: dict[str, None] = {}
        for e in self._entries.values():
            seen[e.group] = None
        return list(seen)

    def entries_for_group(self, group: str) -> list[ParamEntry]:
        return [e for e in self._entries.values() if e.group == group]

    def all_entries(self) -> Iterator[ParamEntry]:
        return iter(self._entries.values())

    def __contains__(self, key: str) -> bool:
        return key in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    # -- Persistence ----------------------------------------------------------

    def save(self, path: str | Path) -> None:
        """Save the sliders and every value that was set to a JSON file, which ``--params`` also reads."""
        data = {k: e.value for k, e in self._entries.items() if e.overridden or e.module is None}
        Path(path).write_text(json.dumps(data, indent=2))

    def load(self, path: str | Path) -> None:
        """Load values from a JSON preset file."""
        data = json.loads(Path(path).read_text())
        for k, v in data.items():
            if k in self._entries:
                self.set(k, v)


def _description(entry: ParamEntry | None) -> tuple[Any, ...] | None:
    if entry is None:
        return None
    return entry.group, entry.name, entry.default, entry.min, entry.max, entry.doc, entry.shown


_active: ParamStore | None = None


def active_store() -> ParamStore | None:
    """The store that modules built now register with, set by the running loop or tool. ``None`` outside one."""
    return _active


def set_active_store(store: ParamStore | None) -> ParamStore | None:
    """Make *store* the active one, and return the one before it."""
    global _active
    previous, _active = _active, store
    return previous


@contextmanager
def use_store(store: ParamStore) -> Iterator[ParamStore]:
    """Make *store* the active one inside this block."""
    previous = set_active_store(store)
    try:
        yield store
    finally:
        set_active_store(previous)


def module_name(cls: type) -> str:
    """The name of a module of class *cls* that is given none: snake case, without ``Module``."""
    name = cls.__name__
    return _WORD_START.sub("_", name.removesuffix("Module") or name).lower()


def merge_values(values: Mapping[str, float] | None, path: str | None) -> dict[str, float]:
    """The numbers of ``--params`` *path*, a JSON object of key and number, with ``--set`` *values* over them."""
    if path is None:
        return dict(values or {})
    hint = 'Give a JSON file such as {"umbra.flow": 1.5}.'
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except OSError as exc:
        raise ObliqueError("PARAM_FILE_INVALID", f"Cannot read '{path}': {exc.strerror}.", hint) from exc
    except ValueError as exc:
        raise ObliqueError("PARAM_FILE_INVALID", f"'{path}' is not JSON: {exc}", hint) from exc
    if not isinstance(data, dict):
        raise ObliqueError("PARAM_FILE_INVALID", f"'{path}' does not hold a JSON object.", hint)
    for key, value in data.items():
        if not isinstance(value, (int, float)):
            raise ObliqueError("PARAM_FILE_INVALID", f"'{key}' in '{path}' is not a number.", hint)
    return {**{key: float(value) for key, value in data.items()}, **(values or {})}
