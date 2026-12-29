"""Numeric values of a module's params: how they are declared, and which fields are numeric."""

from __future__ import annotations

import collections.abc
import dataclasses
import types
from dataclasses import dataclass
from enum import Enum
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
