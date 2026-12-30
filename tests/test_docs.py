"""The Python examples in the documentation run.

Each fenced ``python`` block that follows a ``<!-- runnable -->`` comment is executed. A block
that defines ``oblique_patch`` also has that patch built and rendered for one frame.
"""

import re
from pathlib import Path

import pytest

from tests.conftest import create_gpu_context

_ROOT = Path(__file__).resolve().parents[1]
_DOCS = ("README.md", "CLAUDE.md", "docs/agent-guide.md", "docs/blocks.md")
_RUNNABLE = re.compile(r"^<!-- runnable -->\n```python\n(.*?)^```$", re.MULTILINE | re.DOTALL)
_PYTHON_FENCE = re.compile(r"^```python$", re.MULTILINE)
_WIDTH, _HEIGHT = 320, 180


def _runnable_blocks(doc: str) -> list[str]:
    return _RUNNABLE.findall((_ROOT / doc).read_text(encoding="utf-8"))


_BLOCKS = [
    pytest.param(source, id=f"{doc}-{index}") for doc in _DOCS for index, source in enumerate(_runnable_blocks(doc))
]


def test_every_readme_example_is_runnable() -> None:
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert len(_runnable_blocks("README.md")) == len(_PYTHON_FENCE.findall(readme))


@pytest.mark.parametrize("doc", _DOCS)
def test_doc_has_a_renderable_patch(doc: str) -> None:
    assert any("def oblique_patch(" in source for source in _runnable_blocks(doc))


@pytest.mark.parametrize("source", _BLOCKS)
def test_example_runs(source: str, monkeypatch: pytest.MonkeyPatch, audio_cache: Path) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(audio_cache))
    namespace: dict[str, object] = {"__name__": "doc_example"}
    exec(compile(source, "<doc example>", "exec"), namespace)

    factory = namespace.get("oblique_patch")
    if factory is None:
        assert "ObliquePatch(" not in source, "a patch example must define oblique_patch"
        return

    from oblique.core.frame_analysis import analyze_frame
    from oblique.core.headless_renderer import HeadlessRenderer

    create_gpu_context().release()
    with HeadlessRenderer(factory(_WIDTH, _HEIGHT), _WIDTH, _HEIGHT) as renderer:
        frame = renderer.render_frame(1.0)

    assert not analyze_frame(frame)["is_blank"]
