"""How the page was left, for the next patch and the next day: ``~/.config/oblique/page.json``.

The address of the page is new for each run, and the Mac app's web view keeps nothing, so a browser's own
storage would forget it.
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oblique.core.av_config import config_path
from oblique.core.errors import ObliqueError


def _between(low: float, high: float, what: str, whole: bool = False) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        number = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        if not number or not low <= value <= high:
            raise ObliqueError("USAGE_ERROR", f"{what} is from {low:g} to {high:g}, got {value!r}.")
        return round(value) if whole else value

    return check


def _name(value: Any) -> str:
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 200:
        raise ObliqueError("USAGE_ERROR", f"The MIDI inputs are all, none or part of a name, got {value!r}.")
    return value


_CHECKS: dict[str, Callable[[Any], Any]] = {
    "panel": _between(200, 10_000, "The width of the panel in pixels", whole=True),
    "scale": _between(0.1, 2, "The factor on the size that is drawn"),
    "midi": _name,  # the inputs to hear, as --midi has them
}


_writing = threading.Lock()  # the page may set two things at once, and each is read, changed and written


def recall(name: str) -> Any:
    """What was kept as *name*, or ``None`` if nothing was or it is no good."""
    try:
        return _CHECKS[name](_read()[name])
    except (KeyError, ObliqueError):
        return None


def remember(name: str, value: Any) -> None:
    """Keep *value* as *name*, or with ``None`` nothing."""
    if value is not None:
        value = _CHECKS[name](value)
    with _writing:
        kept = {other: old for other, old in _read().items() if other != name}
        _write(kept if value is None else {**kept, name: value})


def _write(kept: dict[str, Any]) -> None:
    path = _file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".json.tmp")
        draft.write_text(json.dumps(kept) + "\n", encoding="utf-8")
        draft.replace(path)
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot remember the settings of the page in '{path}': {exc}") from exc


def _read() -> dict[str, Any]:
    try:
        kept = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _file() -> Path:
    return config_path().with_name("page.json")
