"""A small picture of each patch that was played, for the list that Oblique.app opens patches from.

The app names the folder in ``OBLIQUE_STILLS``. Without it nothing is kept.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from oblique.control.show import Show

WIDTH = 160
FIRST_S = 8.0  # of playing: most patches have come up by then
AGAIN_S = 4.0  # later, if it was dark


def still_name(patch: str) -> str:
    """The name of the picture of *patch*. ``still(of:)`` in ``macos/Oblique.swift`` makes the same."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", patch) + ".png"


def keep_still(show: Show, patch: str) -> None:
    """Keep what *show* draws once it has played for a while and is not dark."""
    folder = os.environ.get("OBLIQUE_STILLS")
    if not folder:
        return
    from oblique.control.server import write_png
    from oblique.core.logger import warning
    from oblique.core.targets import unpack_pixels

    target = Path(folder) / still_name(patch)
    left = FIRST_S

    def look(dt: float) -> None:
        nonlocal left
        if left <= 0:
            return
        left -= dt
        if left > 0:
            return
        picture = show.runner.present
        raw = picture.read()
        if unpack_pixels(raw, picture.size, picture.dtype)[..., :3].max() < 0.1:
            left = AGAIN_S
            return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return warning(f"No picture of the patch is kept: {exc}")
        show.server.defer(write_png, raw, picture.size, picture.dtype, target, WIDTH, 0.0, False)

    show.on_frame(look)
