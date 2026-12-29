#!/usr/bin/env python3
"""Rewrite imports of the old top-level packages to the ``oblique`` package.

Usage::

    python tools/migrate_imports.py <path>...

A file is rewritten whatever its suffix. A directory is searched for ``.py`` and ``.md``
files. Only import statements at the start of a line are changed, so module names held in
strings (``importlib.import_module("core.renderer")``) have to be updated by hand.
"""

import re
import sys
from collections.abc import Iterator
from pathlib import Path

NAMES = ("core", "modules", "inputs", "processing", "cli", "live")
_SUFFIXES = (".py", ".md")
_SKIPPED_DIRS = {".git", ".venv", "venv", "__pycache__", "build", "dist", "external"}

_OLD = "|".join(NAMES)
_FROM = re.compile(rf"^([ \t]*)from (?=(?:{_OLD})(?:\.|[ \t]))", re.MULTILINE)
_ITEM = r"[\w.]+(?:[ \t]+as[ \t]+\w+)?"
_IMPORT = re.compile(
    rf"^([ \t]*)import[ \t]+({_ITEM}(?:[ \t]*,[ \t]*{_ITEM})*)([ \t]*(?:#[^\r\n]*)?)(?=\r?$)", re.MULTILINE
)


def _rewrite_import(match: re.Match) -> str:
    """Rewrite one ``import a.b as c, d`` statement, keeping the names it binds."""
    indent, items, comment = match.groups()
    parsed = [item.split() for item in items.split(",")]
    if not any(words[0].partition(".")[0] in NAMES for words in parsed):
        return match.group(0)

    lines = []
    for words in parsed:
        module, alias = words[0], words[2] if len(words) == 3 else None
        top, dot, _ = module.partition(".")
        suffix = f" as {alias}" if alias else ""
        if top not in NAMES:
            lines.append(f"import {module}{suffix}")
        elif alias and dot:
            lines.append(f"import oblique.{module} as {alias}")
        elif dot:
            # ``import core.x`` also binds ``core``, which the code goes on to use.
            lines += [f"import oblique.{module}", f"from oblique import {top}"]
        else:
            lines.append(f"from oblique import {module}{suffix}")
    lines[0] += comment
    return "\n".join(indent + line for line in lines)


def migrate_source(source: str) -> str:
    """Return *source* with its old imports rewritten. Running it twice changes nothing."""
    return _IMPORT.sub(_rewrite_import, _FROM.sub(r"\1from oblique.", source))


def _files(path: Path) -> Iterator[Path]:
    if not path.is_dir():
        yield path
        return
    for child in sorted(path.rglob("*")):
        relative = child.relative_to(path)
        if child.is_file() and child.suffix in _SUFFIXES and not _SKIPPED_DIRS.intersection(relative.parts):
            yield child


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: migrate_imports.py <path>...", file=sys.stderr)
        return 2
    missing = [arg for arg in argv if not Path(arg).exists()]
    if missing:
        print(f"migrate_imports.py: no such path: {', '.join(missing)}", file=sys.stderr)
        return 2
    for arg in argv:
        for path in _files(Path(arg)):
            old = path.read_bytes().decode("utf-8")
            new = migrate_source(old)
            if new != old:
                path.write_bytes(new.encode("utf-8"))
                print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
