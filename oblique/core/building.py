"""What a patch builds while it is loaded: its inputs and its modules.

:func:`~oblique.core.patch_loader.load_patch` opens :func:`recording` around the patch's code. Inputs
and modules add themselves as they are built. When a patch is loaded again, an input that is asked
for with the same arguments as a running one *is* the running one, so a reload interrupts nothing.
"""

from __future__ import annotations

import inspect
import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from oblique.core.paths import package_root

if TYPE_CHECKING:
    from oblique.inputs.base_input import BaseInput
    from oblique.modules.core.base_av_module import BaseAVModule


@dataclass
class Built:
    """Everything built in a :func:`recording` block, in order."""

    inputs: list[BaseInput] = field(default_factory=list)  # reused ones too
    modules: list[BaseAVModule] = field(default_factory=list)
    running: list[BaseInput] = field(default_factory=list)  # may still be handed out, each of them once
    reused: list[BaseInput] = field(default_factory=list)  # handed out


_open: Built | None = None
_PACKAGE = os.path.join(package_root(), "")
_LOADER = os.path.join(package_root(), "core", "patch_loader.py")


@contextmanager
def recording(running: Sequence[BaseInput] = ()) -> Iterator[Built]:
    """Record what is built inside the block, handing out the *running* inputs where they match."""
    global _open
    previous, _open = _open, Built(running=list(running))
    try:
        yield _open
    finally:
        _open = previous


def note_module(module: BaseAVModule) -> None:
    if _open is not None:
        module.made_at = lines_that_make(module)
        _open.modules.append(module)


def lines_that_make(module: BaseAVModule) -> list[tuple[str, int]]:
    """The file and line of the patch that build *module*, and then those that called for it, innermost first."""
    found = []
    frame = sys._getframe(1)  # up to what called the module's constructor or one that extends it
    while frame is not None and frame.f_code.co_filename != _LOADER:
        file = frame.f_code.co_filename
        own = frame.f_code.co_name == "__init__" and frame.f_locals.get("self") is module
        if not own and not file.startswith((_PACKAGE, "<")):
            found.append((file, frame.f_lineno))
        frame = frame.f_back
    return found


def make_input(cls: type, make: Callable[..., BaseInput], args: tuple, kwargs: dict[str, Any]) -> BaseInput:
    """Build an input of class *cls* with *make*, or return the running one with the same arguments."""
    global _open
    built = _open
    if built is None:
        return make(*args, **kwargs)
    key = _key(cls, args, kwargs)
    found = next((item for item in built.running if _same(getattr(item, "_built_from", None), key)), None)
    if found is not None:
        built.running.remove(found)
        built.reused.append(found)
    else:
        _open = None  # an input inside this one is this one's to start and stop
        try:
            found = make(*args, **kwargs)
        finally:
            _open = built
        setattr(found, "_built_from", key)
    built.inputs.append(found)
    return found


def is_reused(item: BaseInput) -> bool:
    """Whether the patch being loaded was given *item* because it was there before."""
    return _open is not None and item in _open.reused


def _key(cls: type, args: tuple, kwargs: dict[str, Any]) -> tuple[str, str, dict[str, Any], object] | None:
    """The class by name, as a reload makes it anew, every argument, defaults included, and what else decides."""
    try:
        bound = inspect.signature(cls.__init__).bind(None, *args, **kwargs)
    except TypeError:
        return None  # building it reports what is wrong with the arguments
    bound.apply_defaults()
    return cls.__module__, cls.__qualname__, bound.arguments, cls.made_under()


def _same(one: Any, other: Any) -> bool:
    try:
        return other is not None and bool(one == other)
    except ValueError:  # arrays do not compare to one truth value
        return False
