"""Every cookbook recipe renders, stays short, and has its page and thumbnail."""

import importlib
import json
from pathlib import Path

import pytest

from tests.conftest import create_gpu_context

_ROOT = Path(__file__).resolve().parents[1]
_RECIPES = _ROOT / "projects" / "cookbook"
_DOCS = _ROOT / "docs" / "cookbook"
_NAMES = sorted(path.parent.name for path in _RECIPES.glob("*/patch.py"))
_WIDTH, _HEIGHT = 320, 180


def test_there_are_twelve_recipes() -> None:
    assert len(_NAMES) == 12


@pytest.mark.parametrize("name", _NAMES)
def test_recipe_is_short(name: str) -> None:
    assert len((_RECIPES / name / "patch.py").read_text().splitlines()) <= 60


@pytest.mark.parametrize("name", _NAMES)
def test_recipe_has_a_page_and_a_thumbnail(name: str) -> None:
    index = (_DOCS / "index.md").read_text()
    page = (_DOCS / f"{name}.md").read_text()

    assert f"({name}.md)" in index and f"(thumbs/{name}.jpg)" in index
    assert (_DOCS / "thumbs" / f"{name}.jpg").is_file()
    assert (_DOCS / f"{name}.jpg").stat().st_size < 250_000
    assert f"({name}.jpg)" in page


@pytest.mark.extended
@pytest.mark.parametrize("name", _NAMES)
def test_recipe_renders_a_frame(name: str, monkeypatch: pytest.MonkeyPatch, audio_cache: Path) -> None:
    from oblique.core.frame_analysis import analyze_frame
    from oblique.core.headless_renderer import HeadlessRenderer

    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(audio_cache))
    create_gpu_context().release()
    patch = importlib.import_module(f"projects.cookbook.{name}.patch").oblique_patch(_WIDTH, _HEIGHT)
    with HeadlessRenderer(patch, _WIDTH, _HEIGHT) as renderer:
        frame = renderer.render_single(12.0)

    assert not analyze_frame(frame)["is_blank"]


def test_presets_of_playable_name_its_knobs(monkeypatch: pytest.MonkeyPatch, audio_cache: Path) -> None:
    from oblique.toolkit import list_params

    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(audio_cache))
    create_gpu_context().release()
    ranges = {p.key: (p.min, p.max) for p in list_params(patch="projects.cookbook.playable.patch").params}
    knobs = importlib.import_module("projects.cookbook.playable.patch").KNOBS.values()
    presets = sorted((_RECIPES / "playable" / "presets").glob("*.json"))

    assert len(presets) == 4
    for preset in presets:
        values = json.loads(preset.read_text())["values"]
        assert set(values) == set(knobs)
        for key, value in values.items():
            low, high = ranges[key]
            assert low <= value <= high, (preset.name, key)
