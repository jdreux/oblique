"""Numeric values of a module's params: how they are declared, and which fields are numeric."""

from __future__ import annotations

import collections.abc
import dataclasses
import types
import weakref
from dataclasses import dataclass
from enum import Enum
from numbers import Number
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

Kind = Literal["float", "int", "bool"]

# Fields of BaseAVParams. They are not values to play with, so they have no key.
STRUCTURAL_FIELDS = frozenset({"width", "height", "name"})
_KINDS: tuple[tuple[type, Kind], ...] = ((float, "float"), (int, "int"), (bool, "bool"))


def param(default: Any, *, min: float, max: float, step: float | None = None, unit: str = "", doc: str = "") -> Any:
    """A dataclass field for a numeric value of a module, with its range::

    @dataclass
    class GlowParams(BaseAVParams):
        radius: ParamFloat = param(8.0, min=0.0, max=64.0, unit="px", doc="Reach of the glow.")
    """
    metadata = {"min": min, "max": max, "step": step, "unit": unit, "description": doc}
    return dataclasses.field(default=default, metadata=metadata)


@dataclass(frozen=True)
class NumericField:
    """One numeric field of a params class. ``pair`` is a two-number field, such as a direction."""

    name: str
    kind: Kind
    pair: bool
    min: float | None  # None when the field does not declare it
    max: float | None
    step: float | None
    unit: str
    doc: str

    def range_for(self, value: float) -> tuple[float, float]:
        """The declared range, or one derived from *value*: 0 to twice the value, and at least 0 to 1."""
        if self.kind == "bool":
            return 0.0, 1.0
        # A negative value would otherwise lie outside its own range.
        low = self.min if self.min is not None else min(0.0, 2.0 * value)
        high = self.max if self.max is not None else max(1.0, 2.0 * value)
        return float(low), float(high)


def field_hints(params_cls: type) -> dict[str, Any]:
    """The type hints of a params class, or its raw annotations if one of them cannot be resolved."""
    try:
        return get_type_hints(params_cls)
    except Exception:
        return {field.name: field.type for field in dataclasses.fields(params_cls)}


def numeric_fields(params: Any) -> list[NumericField]:
    """The numeric fields of a params class or instance, in order.

    With an instance, a field whose hint says nothing is judged by its value.
    """
    if not dataclasses.is_dataclass(params):
        return []
    hints = field_hints(params if isinstance(params, type) else type(params))
    found = []
    for field in dataclasses.fields(params):
        if field.name in STRUCTURAL_FIELDS:
            continue
        hint = hints.get(field.name, field.type)
        if (hint is Any or isinstance(hint, str)) and not isinstance(params, type):
            hint = type(getattr(params, field.name))
        numeric = _numeric_hint(hint)
        if numeric is None:
            continue
        kind, pair = numeric
        meta = field.metadata
        found.append(
            NumericField(
                field.name,
                kind,
                pair,
                meta.get("min"),
                meta.get("max"),
                meta.get("step"),
                meta.get("unit", ""),
                meta.get("description", ""),
            )
        )
    return found


def is_bound(value: Any) -> bool:
    """Whether a param is a function or a processing operator, read again for every frame."""
    return callable(value) or hasattr(value, "process")


def _numeric_hint(hint: Any) -> tuple[Kind, bool] | None:
    """The kind of number *hint* stands for, and whether it is two of them. ``None`` if it is no number."""
    if isinstance(hint, type) and get_origin(hint) is None:
        if issubclass(hint, Enum):
            return None
        if issubclass(hint, bool):
            return "bool", False
        return next(((kind, False) for base, kind in _KINDS if issubclass(hint, base)), None)

    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, types.UnionType):
        members = [_numeric_hint(arg) for arg in args if arg is not type(None)]
        if not members or None in members:
            return None
        kinds = [kind for kind, _ in members]
        return next(kind for _, kind in _KINDS if kind in kinds), any(pair for _, pair in members)
    if origin is tuple:
        parts = [_numeric_hint(arg) for arg in args if arg is not Ellipsis]
        if len(args) != 2 or len(parts) != 2 or None in parts or any(pair for _, pair in parts):
            return None
        return parts[0][0], True
    if origin is collections.abc.Callable:
        return _numeric_hint(args[-1])
    if hasattr(origin, "process") and args:  # BaseProcessingOperator[float]
        return _numeric_hint(args[0])
    return None


_hints: weakref.WeakKeyDictionary[type, dict[str, Any]] = weakref.WeakKeyDictionary()


def wrong_kinds(params: Any) -> list[tuple[str, str, str]]:
    """The fields of *params* whose value their hint does not allow: name, what it takes, and what it was given.

    It judges the kind of a value, not its range. Functions and operators pass, as what they return is only
    known in a frame, and so does everything under a hint that says nothing.
    """
    if not dataclasses.is_dataclass(params):
        return []
    hints = _hints.get(type(params))
    if hints is None:
        hints = _hints[type(params)] = field_hints(type(params))
    found = []
    for field in dataclasses.fields(params):
        value, hint = getattr(params, field.name), hints.get(field.name, Any)
        # A default is the module's own affair, whatever its hint says.
        if value is field.default or is_bound(value) or _allows(hint, value):
            continue
        shown = repr(value) if isinstance(value, (str, Number, tuple, list, type(None))) else type(value).__name__
        found.append((field.name, _in_words(hint), shown if len(shown) <= 60 else shown[:57] + "..."))
    return found


def _allows(hint: Any, value: Any) -> bool:
    """Whether *value* is of a kind that *hint* names. True if in doubt."""
    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, types.UnionType):
        return any(_allows(arg, value) for arg in args)
    if origin is Literal:
        return value in args
    if origin is collections.abc.Callable or hasattr(origin, "process"):
        return is_bound(value)
    if origin in (tuple, list):
        if isinstance(value, str) or not hasattr(value, "__len__"):
            return False
        if origin is list or Ellipsis in args:
            return all(is_bound(item) or _allows(args[0], item) for item in value)
        return len(value) == len(args) and all(is_bound(v) or _allows(a, v) for a, v in zip(args, value))
    if not isinstance(hint, type) or origin is not None:
        return True
    if issubclass(hint, (int, float)) and not issubclass(hint, Enum):
        # NumPy's numbers too, and arrays of one
        return not isinstance(value, (str, bytes)) and (hasattr(value, "__float__") or hasattr(value, "__index__"))
    if issubclass(hint, Enum) and issubclass(hint, str) and value in {item.value for item in hint}:
        return True  # such a member equals its text
    # By name, as a reload makes the classes of a patch anew.
    names = {(cls.__module__, cls.__qualname__) for cls in type(value).__mro__}
    return (hint.__module__, hint.__qualname__) in names or getattr(hint, "_is_protocol", False)


def _in_words(hint: Any) -> str:
    """What *hint* allows, for a person: ``a number or None``."""
    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, types.UnionType):
        return " or ".join(dict.fromkeys(_in_words(arg) for arg in args))
    if origin is Literal:
        return " or ".join(repr(arg) for arg in args)
    if origin is collections.abc.Callable or hasattr(origin, "process"):
        return "a function"
    if origin is list or (origin is tuple and Ellipsis in args):
        return f"a list ({_in_words(args[0])} each)"
    if origin is tuple:
        return f"{len(args)} values in brackets"
    if hint is type(None):
        return "None"
    return _class_in_words(hint) if isinstance(hint, type) else str(hint)


def _class_in_words(hint: type) -> str:
    if issubclass(hint, Enum):
        return f"a {hint.__name__}, such as {hint.__name__}.{next(iter(hint)).name}"
    words = ((bool, "True or False"), ((int, float), "a number"), (str, "a text"))
    return next((text for kind, text in words if issubclass(hint, kind)), f"a {hint.__name__}")
