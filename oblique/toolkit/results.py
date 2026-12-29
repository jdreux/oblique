"""What tools return: dataclasses that turn into JSON, and into a short text for people."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from pathlib import PurePath
from typing import Any


class ImagePath(str):
    """The absolute path of an image that the caller may want to look at. The MCP server sends it along."""


def to_json(value: Any) -> Any:
    """*value* as plain JSON data: lists for tuples, numbers for NumPy ones, ``None`` for NaN and infinity."""
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: to_json(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, dict):
        return {str(key): to_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(item) for item in value]
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, (str, PurePath)):
        return str(value)
    if hasattr(value, "tolist"):  # a NumPy number or array
        return to_json(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def image_paths(value: Any) -> list[ImagePath]:
    """Every :class:`ImagePath` anywhere inside a result, in field order."""
    if isinstance(value, ImagePath):
        return [value]
    if is_dataclass(value) and not isinstance(value, type):
        value = [getattr(value, field.name) for field in fields(value)]
    elif isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        return [path for item in value for path in image_paths(item)]
    return []


@dataclass
class Result:
    """Base class of every result. A subclass is a dataclass whose fields are the JSON result."""

    def to_dict(self) -> dict[str, Any]:
        return to_json(self)

    @property
    def exit_code(self) -> int:
        """What the command exits with. Not 0 for a completed check that found failures."""
        return 0

    def summary(self) -> str:
        """What the command prints without ``--json``. Override it with something shorter."""
        return json.dumps(self.to_dict(), indent=2)
