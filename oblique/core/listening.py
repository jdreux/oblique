"""Which features of the sound are read, for whoever wants to know.

``AudioFeatures`` and ``Score`` declare their features with :class:`heard` in place of ``property``, and
operators report in ``process()``. Nobody listens as a rule, and then a read costs one check.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

_tell: Callable[[str], None] | None = None


@contextmanager
def reporting_reads(tell: Callable[[str], None]) -> Iterator[None]:
    """Call *tell* with the name of each feature that is read inside the block.

    What a feature reads to work itself out is not reported.
    """
    global _tell
    before, _tell = _tell, tell
    try:
        yield
    finally:
        _tell = before


def read_as(name: str, read: Callable[[], Any]) -> Any:
    """The result of *read*, reported as one read of *name*."""
    global _tell
    tell = _tell
    if tell is None:
        return read()
    tell(name)
    _tell = None
    try:
        return read()
    finally:
        _tell = tell


class heard(property):
    """A property that is a feature of the sound."""

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        if instance is None:
            return self
        if _tell is None:
            return self.fget(instance)
        return read_as(self.fget.__name__, lambda: self.fget(instance))
