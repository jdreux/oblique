"""Which tests are core and which are extended: see "Tests" in ``CLAUDE.md``."""

from collections.abc import Collection, Iterable

import pytest

extended = pytest.mark.extended


def core_only(names: Iterable[str], *core: str) -> list:
    """Parameters for ``parametrize``: those in *core* run always, the others in the extended suite."""
    names = list(names)
    missing: Collection[str] = set(core) - set(names)
    assert not missing, f"no such parameters: {sorted(missing)}"
    return [name if name in core else pytest.param(name, marks=extended) for name in names]
