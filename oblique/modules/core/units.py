"""Drawing by the pixel: the lengths of modules whose every edge lies exactly between two pixels.

A length is a whole number of units. A unit is one pixel of a frame of about 1080 lines, two at 4K, and in a small
frame several units share a pixel. Shaders draw in units through ``oblique/shaders/units.glsl``.
"""

from __future__ import annotations

from typing import Any

LINES = 1080  # of the frame that lengths are chosen for


def frame_units(width: int, height: int) -> tuple[int, int]:
    """Width and height of a frame in units."""
    per_unit = int(height / LINES + 0.5)
    if per_unit > 1:
        return max(width // per_unit, 1), max(height // per_unit, 1)
    share = max(int(LINES / height + 0.45), 1)  # units to a pixel. From 720 lines up it is one: less is shown, exactly
    return width * share, height * share


def whole(pair: Any, low: int = 1, high: int = 4096) -> tuple[int, int]:
    """Two lengths rounded to whole units, from *low* to *high*."""
    x, y = (min(max(int(round(v)), low), high) for v in pair)
    return x, y


def cells(frame: tuple[int, int], cell: tuple[int, int]) -> tuple[int, int]:
    """Columns and rows of the lattice that covers *frame*. The last ones may be cut."""
    return -(-frame[0] // cell[0]), -(-frame[1] // cell[1])
