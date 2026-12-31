"""What an artist and an agent keep while they build a patch: takes, and a journal of what was said.

It is the folder ``sketchbook/<patch file's name>/`` beside the patch::

    takes/003/take.json      number, note, by, created and the values that were set
    takes/003/files/...      the patch's own files as they were
    takes/003/picture.png    what it looked like
    journal.jsonl            notes, choices and takes, one JSON object per line
    pictures/12.png          the picture a note is about, by the note's id

A take holds the patch file and the Python and shader files in use that are in the patch's folder or
below it. Files elsewhere, such as a module in ``oblique/`` or one shared with other patches, are not
in it.
"""

from __future__ import annotations

import fcntl
import hashlib
import importlib
import importlib.abc
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.edits import Edit, standing
from oblique.core.errors import ObliqueError
from oblique.core.git_revision import checkout
from oblique.core.logger import warning
from oblique.core.patch_loader import parse_patch_reference

if TYPE_CHECKING:
    from oblique.core.param_store import ParamStore

DIRECTORY = "sketchbook"
TAKE_PREFIX = "take:"
_STAGE_LEVEL = "master.level"  # belongs to the night, not to a look
_SKIPPED = {DIRECTORY, "__pycache__", ".git", ".venv", "node_modules"}


@dataclass
class Take:
    """One kept version of a patch."""

    number: int
    note: str
    by: str  # artist, agent or show
    created: str
    values: dict[str, float]  # those that were set over the files
    path: Path
    digest: str = field(repr=False, default="")
    edits: list[Edit] = field(default_factory=list)  # modules that were swapped or dropped over the files

    @property
    def files(self) -> dict[str, Path]:
        """The kept copies, by their path from the patch's folder."""
        root = self.path / "files"
        return {str(path.relative_to(root)): path for path in sorted(root.rglob("*")) if path.is_file()}

    @property
    def picture(self) -> Path | None:
        path = self.path / "picture.png"
        return path if path.is_file() else None


def sketchbook_folder(patch_file: str | Path) -> Path:
    patch_file = Path(patch_file)
    return patch_file.parent / DIRECTORY / patch_file.stem


def patch_path(ref: str) -> Path:
    """The file of the patch *ref* names, found without running it."""
    parsed = parse_patch_reference(ref)
    if parsed.kind == "file":
        path = Path(parsed.source)
    else:
        try:
            spec = importlib.util.find_spec(parsed.module_name)
        except (ImportError, ValueError):
            spec = None
        path = Path(spec.origin) if spec is not None and spec.origin else Path(parsed.source)
    if not path.is_file():
        raise ObliqueError("PATCH_NOT_FOUND", f"The patch '{ref}' was not found.", "Check the name or the path.")
    return path.resolve()


def set_values(store: ParamStore) -> dict[str, float]:
    """The values of *store* that differ from the files because someone set them."""
    return {entry.key: entry.value for entry in store.all_entries() if entry.overridden and entry.key != _STAGE_LEVEL}


# -- takes ------------------------------------------------------------------


def own_files(patch_file: Path, used: Iterable[str | Path]) -> dict[str, Path]:
    """The patch file and those of *used* in its folder or below, by their path from there."""
    root = patch_file.resolve().parent
    found = {}
    for path in {patch_file.resolve(), *(Path(entry).resolve() for entry in used)}:
        if path.is_relative_to(root) and path.is_file():
            relative = path.relative_to(root)
            if not _SKIPPED & set(relative.parts) and "site-packages" not in relative.parts:
                found[str(relative)] = path
    return dict(sorted(found.items()))


def digest(files: Mapping[str, Path], values: Mapping[str, float], edits: Sequence[Edit] = ()) -> str:
    """The same for the same files, values and edits."""
    total = hashlib.sha256()
    for name, path in sorted(files.items()):
        total.update(f"{name}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\0".encode())
    total.update(json.dumps(sorted(values.items())).encode())
    if edits:
        total.update(json.dumps([edit.to_dict() for edit in edits]).encode())
    return total.hexdigest()


def list_takes(patch_file: str | Path) -> list[Take]:
    """The takes of a patch, the oldest first. A broken one is logged and left out."""
    takes = []
    for path in (sketchbook_folder(patch_file) / "takes").glob("[0-9]*"):
        try:
            data = json.loads((path / "take.json").read_text(encoding="utf-8"))
            values = {str(key): float(value) for key, value in data["values"].items()}
            edits = [Edit.from_dict(edit) for edit in data.get("edits", ())]
            about = str(data["note"]), str(data["by"]), str(data["created"])
            takes.append(Take(int(path.name), *about, values, path, edits=edits))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            warning(f"The take in '{path}' cannot be read: {exc}")
    for take in takes:
        take.digest = digest(take.files, take.values, take.edits)
    return sorted(takes, key=lambda take: take.number)


def find_take(patch_file: str | Path, number: int) -> Take:
    takes = list_takes(patch_file)
    for take in takes:
        if take.number == number:
            return take
    hint = f"There are {', '.join(str(take.number) for take in takes)}." if takes else "It has none yet."
    raise ObliqueError("TAKE_NOT_FOUND", f"This patch has no take {number}.", hint)


def save_take(
    patch_file: Path,
    files: Mapping[str, Path],
    values: Mapping[str, float],
    note: str = "",
    by: str = "artist",
    edits: Sequence[Edit] = (),
) -> Take:
    """Keep *files* (see :func:`own_files`), *values* and *edits* as the next take. Its picture is up to the caller."""
    folder = sketchbook_folder(patch_file) / "takes"
    created = _now()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        partial = Path(tempfile.mkdtemp(prefix=".partial-", dir=folder))
        try:
            for name, source in files.items():
                target = partial / "files" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            data = {"note": note, "by": by, "created": created, "values": dict(values)}
            if edits:
                data["edits"] = [edit.to_dict() for edit in edits]
            (partial / "take.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            partial.chmod(0o755)
            number = max((int(path.name) for path in folder.glob("[0-9]*") if path.name.isdecimal()), default=0) + 1
            while True:
                path = folder / f"{number:03d}"
                try:
                    partial.rename(path)
                    break
                except OSError:
                    if not path.exists():
                        raise
                    number += 1  # someone else took it just now
        finally:
            shutil.rmtree(partial, ignore_errors=True)
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot keep a take in '{folder}': {exc}", "Check the folder.") from exc
    take = Take(number, note, by, created, dict(values), path, edits=list(edits))
    take.digest = digest(take.files, take.values, take.edits)
    return take


def restore_files(patch_file: Path, take: Take) -> list[str]:
    """Put the files of *take* back and return the names of those that changed. Files it lacks stay."""
    root = patch_file.resolve().parent
    changed = []
    for name, copy in take.files.items():
        target = root / name
        content = copy.read_bytes()
        if target.is_file() and target.read_bytes() == content:
            continue
        partial = target.with_name(f".{target.name}.partial")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(content)
            os.replace(partial, target)
        except OSError as exc:
            raise ObliqueError("IO_ERROR", f"Cannot write '{target}': {exc}", "Check the folder.") from exc
        changed.append(name)
    return changed


# -- edits that no file has yet ----------------------------------------------


def _edits_path(patch_file: str | Path) -> Path:
    return sketchbook_folder(patch_file) / "edits.json"


def read_edits(patch_file: str | Path) -> tuple[list[Edit], bool]:
    """The modules that were swapped or dropped on the page, and whether an agent was asked to write them."""
    path = _edits_path(patch_file)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [Edit.from_dict(edit) for edit in data["edits"]], bool(data["handed"])
    except FileNotFoundError:
        return [], False
    except (OSError, ValueError, KeyError, TypeError) as exc:
        warning(f"The changes in '{path}' cannot be read: {exc}")
        return [], False


def write_edits(patch_file: str | Path, edits: Sequence[Edit], handed: bool = False) -> None:
    """Keep *edits* for the next show, in place of those that were kept."""
    path = _edits_path(patch_file)
    try:
        if not edits:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(".edits.partial")
        partial.write_text(json.dumps({"edits": [edit.to_dict() for edit in edits], "handed": handed}, indent=2) + "\n")
        os.replace(partial, path)
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot write '{path}': {exc}", "Check the folder.") from exc


# -- journal ----------------------------------------------------------------


def write_journal(patch_file: str | Path, kind: str, by: str, text: str = "", **more: Any) -> dict[str, Any]:
    """Add an entry and return it, with its ``id``. *kind* is note, kept, dropped, take, restored or edits."""
    path = sketchbook_folder(patch_file) / "journal.jsonl"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a+", encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_EX)  # a show and a tool may write at once
            file.seek(0)
            known = _entries(file)
            entry = {"id": known[-1]["id"] + 1 if known else 1, "kind": kind, "by": by, "created": _now()}
            entry |= {"text": text, **{name: value for name, value in more.items() if value is not None}}
            line = json.dumps(entry, ensure_ascii=False)  # to be read as it is, by any program or person
            file.write(line.encode("utf-8", "replace").decode() + "\n")
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot write '{path}': {exc}", "Check the folder.") from exc
    return entry


def spoken(entry: dict[str, Any]) -> str:
    """What the entry says, after the names of the modules that it is about."""
    about = f"[{', '.join(entry['modules'])}] " if entry.get("modules") else ""
    return f"{about}{entry['text']}"


def read_journal(patch_file: str | Path, since: int = 0) -> list[dict[str, Any]]:
    """The entries after the one with id *since*, the oldest first. ``picture`` is an absolute path."""
    folder = sketchbook_folder(patch_file)
    try:
        with (folder / "journal.jsonl").open(encoding="utf-8") as file:
            entries = [entry for entry in _entries(file) if entry["id"] > since]
    except FileNotFoundError:
        return []
    for entry in entries:
        picture = picture_path(patch_file, entry["id"])
        if picture.is_file():
            entry["picture"] = str(picture)
    return entries


def picture_path(patch_file: str | Path, entry: int) -> Path:
    """Where the picture of the journal entry *entry* is, or would be."""
    return sketchbook_folder(patch_file).resolve() / "pictures" / f"{entry}.png"


def _entries(lines: Iterable[str]) -> list[dict[str, Any]]:
    found = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("id"), int):
            found.append(entry)
    return found


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# -- a patch as it was ------------------------------------------------------


@contextmanager
def opened(ref: str) -> Iterator[tuple[str, dict[str, float]]]:
    """Yield a reference that loads *ref*, and the values that belong to it.

    *ref* is a patch, ``git:<rev>:<patch>`` or ``take:<number>:<patch>``. The reference is only good
    inside the block.
    """
    if not ref.startswith(TAKE_PREFIX):
        with checkout(ref) as local:
            yield local, {}
        return
    match = re.fullmatch(r"take:(\d+):(.+)", ref)
    if match is None:
        raise ObliqueError("USAGE_ERROR", f"Expected take:<number>:<patch>, got '{ref}'.")
    patch = match[2]
    file = patch_path(patch)
    take = find_take(file, int(match[1]))
    with tempfile.TemporaryDirectory(prefix="oblique-take-") as temporary:
        copy = Path(temporary).resolve() / file.parent.name
        _overlay(file.parent, take, copy)
        parsed = parse_patch_reference(patch)
        with _imports_from(file.parent, copy):
            local = f"{copy / file.name}:{parsed.function_name}" if parsed.kind == "file" else patch
            with standing(local, take.edits):
                yield local, dict(take.values)


def _overlay(folder: Path, take: Take, copy: Path) -> None:
    """Make *copy* look like *folder* with the files of *take*: links to what is there, and the take's own."""
    kept = take.files

    def link(source: Path, target: Path, prefix: str) -> None:
        target.mkdir()
        for entry in source.iterdir():
            name = f"{prefix}{entry.name}"
            if entry.name in _SKIPPED or name in kept:
                continue
            # Python looks beside a file at its real place, so a folder with code is made, not linked.
            mixed = any(other.startswith(f"{name}/") for other in kept)
            if entry.is_dir() and not entry.is_symlink() and (mixed or any(entry.rglob("*.py"))):
                link(entry, target / entry.name, f"{name}/")
            elif entry.suffix == ".py":
                shutil.copyfile(entry, target / entry.name)
            else:
                (target / entry.name).symlink_to(entry)

    link(folder, copy, "")
    for name, path in kept.items():
        target = copy / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


class _Elsewhere(importlib.abc.MetaPathFinder):
    """Finds the modules whose file is under *folder* in *copy* instead."""

    def __init__(self, folder: Path, copy: Path) -> None:
        self._folder, self._copy = folder, copy
        self._searching = False

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> Any:
        if self._searching:
            return None
        self._searching = True
        try:
            for finder in sys.meta_path:
                found = finder.find_spec(name, path, target) if finder is not self else None
                if found is not None:
                    break
            else:
                return None
        finally:
            self._searching = False
        if not found.origin or not found.has_location:
            return None
        origin = Path(found.origin).resolve()
        if not origin.is_relative_to(self._folder):
            return None
        there = self._copy / origin.relative_to(self._folder)
        inside = [str(there.parent)] if found.submodule_search_locations is not None else None
        return importlib.util.spec_from_file_location(name, there, submodule_search_locations=inside)


@contextmanager
def _imports_from(folder: Path, copy: Path) -> Iterator[None]:
    """Import what is under *folder* from *copy*, then put everything back."""

    def under(root: Path) -> list[str]:
        files = ((name, getattr(module, "__file__", None)) for name, module in list(sys.modules.items()))
        return [name for name, file in files if name != "__main__" and file and Path(file).is_relative_to(root)]

    saved = {name: sys.modules.pop(name) for name in under(folder)}
    finder = _Elsewhere(folder, copy)
    sys.meta_path.insert(0, finder)
    importlib.invalidate_caches()
    try:
        yield
    finally:
        sys.meta_path.remove(finder)
        for name in under(copy):
            del sys.modules[name]
        sys.modules.update(saved)
        importlib.invalidate_caches()
