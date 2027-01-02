"""Changes to a patch that its code does not have yet: a module swapped for another, or left out.

An :class:`Edit` names a module. :func:`apply_edits` makes a list of them in a patch that its factory
has just built, so the same list can be made again each time the code changes. The files are never written:
an agent does that, from the :class:`Outcome` of each edit (docs/building-together.md).
"""

from __future__ import annotations

import dataclasses
import importlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError
from oblique.core.param_store import active_store
from oblique.core.params import STRUCTURAL_FIELDS, field_hints, is_bound, numeric_fields
from oblique.core.registry import ModuleSpec, category_of, discover_modules, output_of
from oblique.modules.core.base_av_module import BaseAVModule, _get_params_class, texture_fields

if TYPE_CHECKING:
    from oblique.core.oblique_patch import ObliquePatch
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

_EFFECTS = ("effects", "composition", "utility")  # categories that make nothing of their own
_NOT_OFFERED = ("DebugModule",)


@dataclasses.dataclass(frozen=True)
class Edit:
    """One change: *module* becomes one of the class *to*, or goes if that is ``None``."""

    module: str
    to: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"module": self.module, "to": self.to}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Edit:
        module, to = data["module"], data["to"]
        if not isinstance(module, str) or not (to is None or isinstance(to, str)):
            raise ValueError(f"This is no edit: {data!r}")
        return cls(module, to)


@dataclasses.dataclass
class Outcome:
    """What became of an edit, for the page and for whoever writes it into the code."""

    module: str
    to: str | None
    was: str | None = None  # the class in the code
    also: list[str] = dataclasses.field(default_factory=list)  # modules that went with one that was dropped
    kept: list[str] = dataclasses.field(default_factory=list)  # values that carried over
    lost: list[str] = dataclasses.field(default_factory=list)  # values and inputs that did not
    values: dict[str, Any] = dataclasses.field(default_factory=dict)  # that the new one starts from
    sound: list[str] = dataclasses.field(default_factory=list)  # values of it that hear the patch's sound
    done: bool = False  # the code has it already
    missing: bool = False  # the code has no such module
    problem: str | None = None  # why it was not made

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


class _CannotEdit(Exception):
    pass


def refused(message: str) -> ObliqueError:
    return ObliqueError("EDIT_NOT_POSSIBLE", message, "The patch is as it was.")


def with_edit(edits: Sequence[Edit], edit: Edit) -> list[Edit]:
    """*edits* and *edit*, in place of an earlier one of the same module."""
    return [*(other for other in edits if other.module != edit.module), edit]


# -- making them ------------------------------------------------------------


def apply_edits(
    patch: ObliquePatch, modules: list[BaseAVModule], edits: Iterable[Edit]
) -> tuple[list[Outcome], list[BaseAVModule]]:
    """Make *edits* in *patch*, which has just been built from *modules*, and bring that list up to date.

    Call it where the patch was built, as it builds modules too. One that cannot be made is left, and its
    outcome says why. Returns the outcomes and the modules that are not to be drawn any more.
    """
    edits = list(edits)
    if not edits:
        return [], []
    editor = _Editor(patch, modules)
    return [editor.make(edit) for edit in edits], editor.gone


class _Editor:
    def __init__(self, patch: ObliquePatch, modules: list[BaseAVModule]) -> None:
        self._patch, self._modules = patch, modules
        self.gone: list[BaseAVModule] = []
        self._instead: dict[int, BaseAVModule | None] = {}  # by uid of one that is gone
        if patch.tick_callback is not None:
            patch.tick_callback = self._redirected(patch.tick_callback)

    def _redirected(self, tick: Callable[[float], BaseAVModule]) -> Callable[[float], BaseAVModule]:
        def edited_tick(t: float) -> BaseAVModule:
            module = tick(t)
            while getattr(module, "uid", None) in self._instead:
                module = self._instead[module.uid]
            if module is None:
                raise refused("Nothing would be left to see.")
            return module

        return edited_tick

    def make(self, edit: Edit) -> Outcome:
        outcome = Outcome(edit.module, edit.to)
        module = next((module for module in self._modules if module.name == edit.module), None)
        if module is None:
            outcome.missing = True
            outcome.problem = f"The code has no module called '{edit.module}' now."
            return outcome
        outcome.was = type(module).__name__
        if outcome.was == edit.to:
            outcome.done = True
            return outcome
        try:
            if edit.to is None:
                self._drop(module, outcome)
            else:
                self._swap(module, edit.to, outcome)
        except _CannotEdit as exc:
            outcome.problem = str(exc)
        return outcome

    # Dropping

    def _drop(self, module: BaseAVModule, outcome: Outcome) -> None:
        """Take *module* out. Its main input takes its place, and what has nothing to work on without it goes too."""
        going = {module.uid: module}
        rest = _left_of(module, going)
        if rest is not None and output_of(type(module)) == "display" and output_of(type(rest)) == "linear":
            raise _CannotEdit(f"'{module.name}' turns the light into the finished picture. Swap it instead.")
        while more := [user for user in self._modules if user.uid not in going and _has_to_go(user, going)]:
            going |= {user.uid: user for user in more}
        for name, scene in (self._patch.scenes or {}).items():
            if _left_of(scene.module, going) is None:
                raise _CannotEdit(f"Nothing would be left to see in the scene '{name}'.")
        instead = {uid: _left_of(each, going) for uid, each in going.items()}
        for user in self._modules:
            if user.uid not in going:
                for field, source in wired(user):
                    if _left_of(source, going) is None:
                        _put(user, field, source, None)
        for uid, each in going.items():
            self._replace(each, instead[uid])
        outcome.also = [each.name for each in going.values() if each is not module]

    # Swapping

    def _swap(self, module: BaseAVModule, to: str, outcome: Outcome) -> None:
        spec = discover_modules().get(to)
        if spec is None:
            raise _CannotEdit(f"There is no module called '{to}'.")
        if not _fits(spec, module):
            raise _CannotEdit(f"'{to}' does not fit in the place of '{module.name}'.")
        store = active_store()
        if store is not None:
            store.forget_module(module)  # the new one takes its name
        new = build_swap(module, spec, self._patch.audio_output, outcome)
        new.made_at = module.made_at  # where the code has the one it replaces
        self._replace(module, new)

    # Both

    def _users(self, module: BaseAVModule) -> Iterator[tuple[BaseAVModule, str]]:
        for user in self._modules:
            for field in dataclasses.fields(user.params):
                own = getattr(user.params, field.name)
                if own is module or (isinstance(own, (list, tuple)) and any(item is module for item in own)):
                    yield user, field.name

    def _replace(self, module: BaseAVModule, by: BaseAVModule | None) -> None:
        if by is not None:
            for user, field in list(self._users(module)):
                if user is not by:
                    _put(user, field, module, by)
            for scene in (self._patch.scenes or {}).values():
                if scene.module is module:
                    scene.module = by
        self._instead[module.uid] = by
        self._modules.remove(module)
        self.gone.append(module)
        store = active_store()
        if store is not None:
            store.forget_module(module)


def _left_of(source: BaseAVModule, going: dict[int, BaseAVModule]) -> BaseAVModule | None:
    """What comes in the place of *source* once the modules in *going* are gone."""
    if source.uid not in going:
        return source
    return next((rest for _, own in wired(source) if (rest := _left_of(own, going)) is not None), None)


def _has_to_go(user: BaseAVModule, going: dict[int, BaseAVModule]) -> bool:
    """Whether *user* makes nothing any more, as one of its inputs has lost what fed it."""
    feeding = wired(user)
    fed = {field for field, source in feeding if _left_of(source, going) is not None}
    empty = [field for field, _ in feeding if field not in fed]
    defaults = {field.name: field.default for field in dataclasses.fields(user.params)}
    main = feeding[0][0] if feeding and category_of(type(user)) in _EFFECTS else None
    return any(field == main or defaults[field] is not None for field in empty)


def _put(user: BaseAVModule, field: str, old: BaseAVModule, new: BaseAVModule | None) -> None:
    own = getattr(user.params, field)
    if isinstance(own, (list, tuple)):
        new = type(own)(new if item is old else item for item in own if item is not old or new is not None)
    setattr(user.params, field, new)


def wired(module: BaseAVModule) -> list[tuple[str, BaseAVModule]]:
    """The inputs of *module* that another module feeds, the main one first."""
    found = []
    for field in texture_fields(type(module.params)):
        own = getattr(module.params, field)
        found += [(field, item) for item in (own if isinstance(own, (list, tuple)) else [own])]
    return [(field, item) for field, item in found if isinstance(item, BaseAVModule)]


# -- another module in the same place ---------------------------------------


def _class_of(spec: ModuleSpec) -> type[BaseAVModule]:
    path, _, name = spec.module_class.rpartition(".")
    return getattr(importlib.import_module(path), name)


def _required(params_cls: type) -> set[str]:
    missing = dataclasses.MISSING
    fields = dataclasses.fields(params_cls)
    return {f.name for f in fields if f.default is missing and f.default_factory is missing} - STRUCTURAL_FIELDS


def _fits(spec: ModuleSpec, module: BaseAVModule) -> bool:
    """Whether a module of *spec* can stand where *module* is: fed by as many, and giving the same kind of light."""
    from oblique.core.catalog import SUPPLIED

    if spec.name in _NOT_OFFERED or spec.name == type(module).__name__:
        return False
    if spec.output != (output_of(type(module)) or "linear"):
        return False
    params_cls = _get_params_class(_class_of(spec))
    slots, required = texture_fields(params_cls), _required(params_cls)
    if required - set(slots) - SUPPLIED:
        return False
    feeding = len({field for field, _ in wired(module)})
    effect = bool(slots) and (spec.category in _EFFECTS or bool(required & set(slots)))
    if not feeding:
        return not effect and not required & set(slots) and spec.category not in _EFFECTS
    return effect and len(required & set(slots)) <= feeding <= len(slots)


def swaps_for(module: BaseAVModule) -> list[ModuleSpec]:
    """The modules of the library that can stand in the place of *module*, by name."""
    specs = (spec for spec in discover_modules().values() if "experimental" not in spec.tags)
    return sorted((spec for spec in specs if _fits(spec, module)), key=lambda spec: spec.name.lower())


def build_swap(
    module: BaseAVModule, spec: ModuleSpec, audio: BaseAudioInput | None, outcome: Outcome | None = None
) -> BaseAVModule:
    """A module of *spec* that is fed as *module* is, with the values that mean the same in both.

    The rest starts from what the catalogue shows it with, and what must hear something hears *audio*.
    """
    from oblique.core import catalog

    outcome = outcome or Outcome(module.name, spec.name)
    cls, old = _class_of(spec), module.params
    params_cls = _get_params_class(cls)
    values: dict[str, Any] = {name: getattr(old, name) for name in STRUCTURAL_FIELDS} | {"name": module.name}

    slots = texture_fields(params_cls)
    inputs = {field: getattr(old, field) for field, _ in wired(module)}  # a list of them goes in as one
    placed = {field: field for field in inputs if field in slots}
    for field in inputs:
        free = [slot for slot in slots if slot not in placed.values()]
        if field not in placed and free:
            placed[field] = free[0]
    values |= {slot: inputs[field] for field, slot in placed.items()}
    outcome.lost = [field for field in inputs if field not in placed]

    ours, theirs = _changed_values(old), {numeric.name: numeric for numeric in numeric_fields(params_cls)}
    was = {numeric.name: numeric for numeric in numeric_fields(type(old))}
    hints, old_hints = field_hints(params_cls), field_hints(type(old))
    for name, value in ours.items():
        if name in was and name in theirs:
            one, other = was[name], theirs[name]
            same = (one.pair, one.unit, one.kind == "bool") == (other.pair, other.unit, other.kind == "bool")
            low, high = theirs[name].min, theirs[name].max
            parts = value if isinstance(value, (tuple, list)) else (value,)
            fits = all(is_bound(part) or low is None or high is None or low <= part <= high for part in parts)
        else:
            same = name in hints and name not in theirs and hints[name] == old_hints.get(name)
            fits = not isinstance(value, str)  # the same word may name another thing
        if same and fits:
            values[name] = value
            outcome.kept.append(name)
        else:
            outcome.lost.append(name)

    shown = {k: v for k, v in catalog.PREVIEW_VALUES.get(spec.name, {}).items() if k not in values}
    outcome.values = shown
    values |= shown
    extra: dict[str, Any] = {}
    if audio is not None:
        heard = catalog.supply_sound(spec, params_cls, audio, values)
        extra = catalog.analysers(cls, params_cls, spec.name, audio)
        outcome.sound = [*heard, *extra]
        values |= heard
    missing = _required(params_cls) - values.keys()
    if missing:
        raise _CannotEdit(f"'{spec.name}' needs {', '.join(sorted(missing))}, which this patch cannot give it.")
    return cls(params_cls(**values), **extra)


def _changed_values(params: Any) -> dict[str, Any]:
    """The fields of *params* that the patch gave a value of its own, apart from its inputs."""
    pictures = set(texture_fields(type(params)))
    found = {}
    for field in dataclasses.fields(params):
        if field.name in STRUCTURAL_FIELDS or field.name in pictures:
            continue
        value = getattr(params, field.name)
        default = field.default
        if field.default_factory is not dataclasses.MISSING:
            default = field.default_factory()
        if value is None or value is default:
            continue
        try:
            if bool(value == default):
                continue
        except ValueError:  # arrays do not compare to one truth value
            pass
        found[field.name] = value
    return found


# -- a take that has some ---------------------------------------------------

_standing: dict[str, tuple[list[Edit], dict[str, float]]] = {}  # by patch reference


@contextmanager
def standing(ref: str, edits: Sequence[Edit], values: Mapping[str, float] | None = None) -> Iterator[None]:
    """Make *edits* whenever the patch *ref* is loaded inside the block, and room in the ranges for *values*."""
    before = _standing.get(ref)
    _standing[ref] = list(edits), dict(values or {})
    try:
        yield
    finally:
        if before is None:
            del _standing[ref]
        else:
            _standing[ref] = before


def standing_edits(ref: str) -> list[Edit]:
    return _standing[ref][0] if ref in _standing else []


def standing_values(ref: str) -> dict[str, float]:
    return _standing[ref][1] if ref in _standing else {}
