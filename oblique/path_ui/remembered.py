"""How the page was left, for the next patch and the next day: ``~/.config/oblique/page.json``.

The address of the page is new for each run, and the Mac app's web view keeps nothing, so a browser's own
storage would forget it.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from oblique.core.av_config import config_path
from oblique.core.errors import ObliqueError

PANEL = "panel"  # the width of the side panel, in pixels
_WIDTHS = (200, 10_000)


def panel_width() -> int | None:
    """The width that the side panel was dragged to, or ``None`` if it never was."""
    try:
        width = json.loads(_file().read_text(encoding="utf-8"))[PANEL]
        return _checked(width)
    except (OSError, ValueError, TypeError, KeyError, ObliqueError):
        return None


def remember_panel_width(width: float | None) -> None:
    """Keep *width*, or with ``None`` the page's own again."""
    kept = {} if width is None else {PANEL: _checked(width)}
    path = _file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".json.tmp")
        draft.write_text(json.dumps(kept) + "\n", encoding="utf-8")
        draft.replace(path)
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot remember the width of the panel in '{path}': {exc}") from exc


def _file() -> Path:
    return config_path().with_name("page.json")


def _checked(width: float) -> int:
    number = isinstance(width, (int, float)) and not isinstance(width, bool) and math.isfinite(width)
    if not number or not _WIDTHS[0] <= width <= _WIDTHS[1]:
        raise ObliqueError("USAGE_ERROR", f"A width is from {_WIDTHS[0]} to {_WIDTHS[1]} pixels, got {width!r}.")
    return round(width)
