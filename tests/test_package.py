"""The ``oblique`` package layout: public names, asset paths and the import migration script."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.utils.stubs import load_module

_ROOT = Path(__file__).resolve().parents[1]
_HEAVY = ("glfw", "moderngl", "sounddevice")


def _run(code: str, cwd: Path) -> None:
    subprocess.run([sys.executable, "-c", code], cwd=cwd, check=True)


def test_public_names_are_importable(tmp_path: Path) -> None:
    _run("import oblique\nfor name in oblique.__all__:\n    getattr(oblique, name)", tmp_path)


def test_importing_the_tui_entry_point_loads_no_graphics_or_audio(tmp_path: Path) -> None:
    _run(f"import sys, oblique.core.control_tui_main\nassert not set({_HEAVY!r}) & set(sys.modules)", tmp_path)


def test_importing_the_control_client_loads_no_graphics_audio_or_toolkit(tmp_path: Path) -> None:
    unwanted = (*_HEAVY, "numpy", "oblique.toolkit")
    _run(f"import sys, oblique.control.client\nassert not set({unwanted!r}) & set(sys.modules)", tmp_path)


@pytest.mark.parametrize(
    "path",
    ["shaders/passthrough.frag", "external/lygia/draw/fill.glsl", "projects/demo/media/banana.png"],
)
def test_relative_asset_paths_resolve(path: str) -> None:
    from oblique.core.paths import resolve_asset_path

    assert resolve_asset_path(path).is_file()


def test_an_installed_package_reads_the_docs_it_carries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from oblique.core import paths

    assert paths.bundled_doc("agent-guide.md") == _ROOT / "docs/agent-guide.md"
    # site-packages: no pyproject.toml, and a docs folder there belongs to somebody else.
    (tmp_path / "docs").mkdir()
    monkeypatch.setattr(paths, "_PACKAGE_ROOT", tmp_path / "oblique")
    assert paths.bundled_doc("agent-guide.md") == tmp_path / "oblique/docs/agent-guide.md"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("from core.renderer import x", "from oblique.core.renderer import x"),
        ("    from modules import effects", "    from oblique.modules import effects"),
        ("import modules", "from oblique import modules"),
        ("import live as live_module  # noqa", "from oblique import live as live_module  # noqa"),
        ("import core.logger as log", "import oblique.core.logger as log"),
        ("import processing.envelope", "import oblique.processing.envelope\nfrom oblique import processing"),
        ("import os, cli", "import os\nfrom oblique import cli"),
        ("import inputs\r\n", "from oblique import inputs\r\n"),
        ("from projects.demo import x", "from projects.demo import x"),
        ("from corelib import x", "from corelib import x"),
        ("import os", "import os"),
        ("from .core.visual_noise import x", "from .core.visual_noise import x"),
    ],
)
def test_migrate_imports_rewrites_old_names_once(old: str, new: str) -> None:
    migrate = load_module("migrate_imports", _ROOT / "tools" / "migrate_imports.py").migrate_source

    assert migrate(old) == new
    assert migrate(new) == new
