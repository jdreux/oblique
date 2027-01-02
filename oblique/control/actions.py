"""Named things a control can trigger, such as a MIDI note: ``blackout`` or ``preset.load``."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

_actions: dict[str, Callable[..., Any]] = {}


def register_action(name: str, fn: Callable[..., Any]) -> None:
    """Make *fn* what *name* does. A later registration of the same name replaces it."""
    _actions[name] = fn


def run_action(name: str, /, **kw: Any) -> Any:
    """Do *name* and return what it returns. Raises ``KeyError`` for a name nothing registered."""
    return _actions[name](**kw)


def action_names() -> list[str]:
    """The names registered so far, sorted."""
    return sorted(_actions)
