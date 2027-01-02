"""The files of a sketchbook, and patches loaded from a take."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from oblique.core import sketchbook as book
from oblique.core.errors import ObliqueError
from oblique.core.patch_loader import load_module, parse_patch_reference
from oblique.toolkit import take_restore


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """The package ``studio_x.night`` with a patch that imports a file beside it."""
    folder = tmp_path / "studio_x/night"
    folder.mkdir(parents=True)
    for package in (folder, folder.parent):
        (package / "__init__.py").write_text("")
    (folder / "patch.py").write_text(
        "from pathlib import Path\nfrom studio_x.night.shape import SIZE\n"
        "SHADER = Path(__file__).with_name('a.frag').read_text()\n"
        "MEDIA = Path(__file__).with_name('photo.txt').read_text()\n"
    )
    (folder / "shape.py").write_text("SIZE = 1\n")
    (folder / "a.frag").write_text("one")
    (folder / "photo.txt").write_text("a photograph")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield folder / "patch.py"
    for name in [name for name in sys.modules if name.startswith("studio_x")]:
        del sys.modules[name]


def keep(patch: Path, **values: float) -> book.Take:
    used = [patch.with_name("shape.py"), patch.with_name("a.frag"), "/usr/lib/other.py"]
    return book.save_take(patch, book.own_files(patch, used), values, "a note")


@pytest.mark.parametrize("form", ["studio_x.night.patch", "file"])
def test_a_take_loads_with_its_own_files_and_leaves_nothing_behind(project, form) -> None:
    keep(project, **{"a.b": 2.0})
    project.with_name("shape.py").write_text("SIZE = 22\n")
    project.with_name("a.frag").write_text("two")
    ref = form if form != "file" else str(project)

    now = load_module(parse_patch_reference(ref))
    with book.opened(f"take:1:{ref}") as (local, values):
        then = load_module(parse_patch_reference(local))
        assert (then.SHADER, then.MEDIA, values) == ("one", "a photograph", {"a.b": 2.0})
        assert then.SIZE == 1
    assert (now.SIZE, now.SHADER) == (22, "two")
    assert sys.modules["studio_x.night.shape"].SIZE == 22
    assert not any(type(finder).__name__ == "_Elsewhere" for finder in sys.meta_path)


def test_only_files_of_the_patchs_folder_are_kept(project) -> None:
    take = keep(project)
    (project.parent / "sketchbook/x.py").write_text("")
    assert set(take.files) == {"patch.py", "shape.py", "a.frag"}
    assert set(
        book.own_files(project, [project.parent / "sketchbook/x.py", project.parent.parent / "__init__.py"])
    ) == {"patch.py"}
    assert keep(project).number == 2


def test_restoring_keeps_what_was_there_once(project) -> None:
    keep(project)
    project.with_name("shape.py").write_text("SIZE = 3\n")

    first = take_restore(patch=str(project), number=1)
    again = take_restore(patch=str(project), number=2)
    back = take_restore(patch=str(project), number=1)

    assert (first.files, first.saved, again.files) == (["shape.py"], 2, ["shape.py"])
    assert (again.saved, back.saved) == (None, None)
    assert project.with_name("shape.py").read_text() == "SIZE = 1\n"


def test_bad_references_and_broken_files(project) -> None:
    with pytest.raises(ObliqueError) as missing, book.opened(f"take:4:{project}"):
        pass
    assert missing.value.code == "TAKE_NOT_FOUND"
    with pytest.raises(ObliqueError) as wrong, book.opened("take:last:patch.py"):
        pass
    assert wrong.value.code == "USAGE_ERROR"

    broken = keep(project)
    keep(project)
    (broken.path / "take.json").write_text("{")
    assert [take.number for take in book.list_takes(project)] == [2]
    shutil.rmtree(broken.path)

    book.write_journal(project, "note", "artist", "one")
    with (book.sketchbook_folder(project) / "journal.jsonl").open("a") as file:
        file.write("not json\n" + json.dumps({"id": 7, "text": "x"}) + "\n")
    assert book.write_journal(project, "note", "artist", "two")["id"] == 8
    assert [entry["id"] for entry in book.read_journal(project, 1)] == [7, 8]
