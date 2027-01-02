"""The module catalogue: every registered module has a section and a picture."""

import json
import time
from pathlib import Path

import pytest
from PIL import Image

from oblique.core import catalog as build
from oblique.core.frame_analysis import analyze_frame
from oblique.core.registry import ModuleSpec, discover_modules, oblique_module
from oblique.toolkit import catalog, describe_module
from oblique.toolkit.results import ImagePath
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


def known_failures() -> set[str]:
    lines = (ROOT / "docs/catalog/known_failures.txt").read_text(encoding="utf-8").splitlines()
    return {line.split()[0] for line in lines if line.strip() and not line.startswith("#")}


@pytest.mark.extended
def test_the_catalogue_shows_every_module(require_gpu, tmp_path):
    started = time.monotonic()
    result = catalog(out_dir=str(tmp_path))
    assert time.monotonic() - started < 240

    failed = {entry["name"] for entry in result.failed}
    errors = "\n".join(f"{entry['name']}: {entry['error']}" for entry in result.failed)
    assert failed - known_failures() == set(), errors
    assert known_failures() - failed == set(), "these render again: remove them from known_failures.txt"

    names = sorted(discover_modules())
    data = json.loads((tmp_path / "catalog.json").read_text(encoding="utf-8"))
    assert sorted(entry["name"] for entry in data["modules"] + data["failed"]) == names
    index = (tmp_path / "index.md").read_text(encoding="utf-8")
    specs = discover_modules()
    experimental_last = sorted(names, key=lambda name: ("experimental" in specs[name].tags, name))
    assert [line[3:] for line in index.splitlines() if line.startswith("## ")] == experimental_last
    for entry in data["modules"]:
        picture = Image.open(tmp_path / entry["preview"])
        assert picture.width == 768, entry["name"]
        assert entry["ms_per_frame"] > 0
        assert not analyze_frame(_pixels(picture))["is_blank"], entry["name"]


def test_a_module_that_does_not_render_is_listed_and_the_rest_are_built(require_gpu, tmp_path, monkeypatch):
    specs = discover_modules()
    broken = ModuleSpec(**{**vars(specs["DebugModule"]), "name": "NoSuchModule"})
    monkeypatch.setattr(build, "module_specs", lambda: [broken, specs["DebugModule"]])
    (tmp_path / "NoSuchModule.png").write_bytes(b"from an earlier build")

    result = catalog(out_dir=str(tmp_path))

    assert result.modules == ["DebugModule"]
    assert [entry["name"] for entry in result.failed] == ["NoSuchModule"] and result.failed[0]["error"]
    assert not (tmp_path / "NoSuchModule.png").exists()
    assert "**Does not render:**" in (tmp_path / "index.md").read_text(encoding="utf-8")


def test_describe_returns_the_preview_when_there_is_one(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs/catalog").mkdir(parents=True)
    (tmp_path / "docs/catalog/DebugModule.png").write_bytes(b"png")

    shown = describe_module(module_name="debugmodule")

    assert isinstance(shown.preview, ImagePath) and shown.preview == str(tmp_path / "docs/catalog/DebugModule.png")
    assert f"Preview: {shown.preview}" in shown.summary()


def test_a_module_can_carry_an_example():
    @oblique_module("utility", "Shows an example.", ["minimal"], "low", example="Shown(ShownParams(w, h))")
    class Shown:
        pass

    from oblique.core import registry

    try:
        assert registry.get_registry()["Shown"].example == "Shown(ShownParams(w, h))"
    finally:
        registry.discover_modules()


def _pixels(picture):
    import numpy as np

    return np.asarray(picture.convert("RGBA"), dtype=np.float32) / 255.0
