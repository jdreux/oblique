"""Which display a window opens on. Pure, so that it is tested without one."""

from __future__ import annotations

from collections.abc import Sequence

from oblique.core.errors import ObliqueError


def pick_monitor(monitors: Sequence[str], wanted: int | str | None) -> int:
    """The index in *monitors*, the names of the connected displays, of the one *wanted* asks for.

    *wanted* is an index, digits for one, or part of a name, whatever its case. A whole name wins
    over part of another, else the first match does. None is the primary display, which GLFW lists
    first.
    """
    if monitors:
        if wanted is None:
            return 0
        text = str(wanted).strip()
        if isinstance(wanted, int) or text.isdecimal():
            if 0 <= int(text) < len(monitors):
                return int(text)
        elif text:
            folded = [name.casefold() for name in monitors]
            part = text.casefold()
            matches = [i for i, name in enumerate(folded) if name == part] or [
                i for i, name in enumerate(folded) if part in name
            ]
            if matches:
                return matches[0]
    connected = ", ".join(f"{i}: {name}" for i, name in enumerate(monitors)) or "none"
    raise ObliqueError(
        "USAGE_ERROR",
        f"No monitor matches '{wanted}'. Connected monitors: {connected}.",
        "Give --monitor an index or part of a name from 'oblique list-monitors'.",
    )
