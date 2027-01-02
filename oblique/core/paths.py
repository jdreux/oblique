"""Utility helpers for locating installed Oblique assets.

These helpers provide absolute paths to data files bundled with the
installation—fragment shaders, demo patches, templates, etc.  Everything is
resolved relative to the ``oblique`` package directory so the CLI works whether it is executed
from a cloned repository or from an installed wheel/homebrew package.
"""

from __future__ import annotations

import os
from pathlib import Path

Stamp = tuple[int, int, int]

_PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def package_root() -> Path:
    """Return the ``oblique`` package directory, which contains the bundled assets."""

    return _PACKAGE_ROOT


def resolve_asset_path(relative_path: str | Path) -> Path:
    """Resolve an asset path relative to the installed package root.

    Args:
        relative_path: Path to the asset relative to the package directory. A path starting
            with ``projects`` is relative to the directory that contains the package.

    Returns:
        Absolute :class:`Path` to the requested asset.  Absolute inputs are
        returned unchanged.
    """

    path = Path(relative_path)
    if path.is_absolute():
        return path
    # ``projects`` sits next to the package, not inside it.
    if path.parts[:1] == ("projects",):
        return _PACKAGE_ROOT.parent / path
    return _PACKAGE_ROOT / path


def bundled_doc(relative_path: str) -> Path:
    """The path of a file under ``docs/``: in the source checkout, else the copy that ``setup.py`` puts in a wheel."""
    checkout = _PACKAGE_ROOT.parent / "docs"
    # An installed package sits in site-packages, where another project may own a "docs" folder.
    in_checkout = (_PACKAGE_ROOT.parent / "pyproject.toml").is_file()
    return (checkout if in_checkout else _PACKAGE_ROOT / "docs") / relative_path


def file_stamp(path: str | Path) -> Stamp | None:
    """What differs after a file was written or replaced: its time, size and inode. ``None`` if it is missing."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size, info.st_ino
