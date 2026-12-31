"""The studies, which show the building blocks at work, render and move."""

import importlib
from pathlib import Path

import numpy as np
import pytest

from oblique.core.frame_analysis import analyze_frame
from oblique.core.headless_renderer import HeadlessRenderer
from tests.conftest import create_gpu_context

_PROJECTS = Path(__file__).parents[1] / "projects"
_STUDIES = sorted(f"studies.{path.stem}" for path in (_PROJECTS / "studies").glob("*.py") if path.stem != "__init__")
_STUDIES += ["personal.interference", "personal.ledger"]


@pytest.mark.extended
@pytest.mark.parametrize("name", _STUDIES)
def test_study_renders(name: str, monkeypatch: pytest.MonkeyPatch, audio_cache: Path) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(audio_cache))
    create_gpu_context().release()
    study = importlib.import_module(f"projects.{name}")
    with HeadlessRenderer(study.oblique_patch, 160, 90) as renderer:
        frames = list(renderer.iter_frames([12.8 + i / 15 for i in range(10)], 15))

    assert all(np.isfinite(frame).all() for frame in frames)
    seen = analyze_frame(frames[-1])
    assert not seen["is_blank"] and not seen["is_saturated"]
    assert np.abs(frames[-1] - frames[0]).max() > 0.05
