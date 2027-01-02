"""Scaffolds: every patch template passes the check, and a generated module passes its own test."""

import glob
import os
import subprocess
import sys
from pathlib import Path

import pytest

from oblique.core.errors import ObliqueError
from oblique.toolkit.check import check_patch
from oblique.toolkit.scaffold import PATCH_TEMPLATES, scaffold
from tests.conftest import create_gpu_context
from tests.utils.suites import core_only

ROOT = Path(__file__).resolve().parents[2]
PROBE = "ScaffoldProbe"  # the module that is made in the real tree, and removed again
PROBE_SNAKE = "scaffold_probe"


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.mark.parametrize("template", core_only(PATCH_TEMPLATES, "audio"))
def test_each_patch_template_passes_the_check(template, require_gpu, tmp_path):
    result = scaffold(kind="patch", name=f"probe_{template}", template=template, dest=str(tmp_path))
    patch = tmp_path / "projects" / f"probe_{template}" / "patch.py"
    assert {Path(path).name for path in result.files} == {"__init__.py", "patch.py", "README.md"}
    assert patch.is_file()

    report = check_patch(patch=str(patch))

    assert report.status == "pass", report.summary()
    assert report.findings == []


def test_an_existing_file_is_never_overwritten(tmp_path):
    scaffold(kind="patch", name="keep_me", dest=str(tmp_path))
    target = tmp_path / "projects" / "keep_me" / "patch.py"
    target.write_text("# mine\n", encoding="utf-8")

    with pytest.raises(ObliqueError) as caught:
        scaffold(kind="patch", name="keep_me", dest=str(tmp_path))

    assert str(tmp_path / "projects" / "keep_me") in caught.value.message  # the first file that exists
    assert "already exists" in caught.value.message
    assert target.read_text(encoding="utf-8") == "# mine\n"


def test_a_failed_scaffold_writes_nothing(tmp_path):
    (tmp_path / "projects" / "half" / "README.md").parent.mkdir(parents=True)
    (tmp_path / "projects" / "half" / "README.md").write_text("x", encoding="utf-8")

    with pytest.raises(ObliqueError):
        scaffold(kind="patch", name="half", dest=str(tmp_path))

    assert not (tmp_path / "projects" / "half" / "patch.py").exists()


@pytest.mark.parametrize("category, texture", [("generative", False), ("effects", True)])
def test_module_files_land_in_place(category, texture, tmp_path):
    result = scaffold(kind="module", name="Halo", category=category, dest=str(tmp_path))
    base = tmp_path / "oblique" / "modules" / category
    assert (base / "halo.py").is_file()
    assert (base / "shaders" / "halo.frag").is_file()
    assert (tmp_path / "tests" / "modules" / "test_halo.py").is_file()
    assert len(result.files) == 3
    module = (base / "halo.py").read_text(encoding="utf-8")
    assert ("ParamTexture" in module) is texture
    assert "$" not in module and "$" not in (tmp_path / "tests" / "modules" / "test_halo.py").read_text()


def test_bad_names_and_templates_are_usage_errors(tmp_path):
    with pytest.raises(ObliqueError) as caught:
        scaffold(kind="patch", name="Not Snake", dest=str(tmp_path))
    assert caught.value.code == "USAGE_ERROR"
    with pytest.raises(ObliqueError):
        scaffold(kind="patch", name="fine", template="nope", dest=str(tmp_path))
    with pytest.raises(ObliqueError):
        scaffold(kind="module", name="lower", category="effects", dest=str(tmp_path))
    with pytest.raises(ObliqueError):
        scaffold(kind="module", name="Halo", dest=str(tmp_path))


def _env() -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(ROOT), "LIBGL_ALWAYS_SOFTWARE": "1", "OBLIQUE_REQUIRE_GPU": "1"}


@pytest.fixture
def probe_module():
    """Make the probe module in the real tree, and remove every file it made afterwards.

    The registry is read from the tree by a fresh process, so no test in this process sees it.
    """
    made = scaffold(kind="module", name=PROBE, category="generative", dest=str(ROOT)).files
    try:
        yield made
    finally:
        for path in made:
            Path(path).unlink(missing_ok=True)
        for path in glob.glob(str(ROOT / "**" / f"*{PROBE_SNAKE}*.pyc"), recursive=True):
            Path(path).unlink(missing_ok=True)


def test_generated_module_passes_its_test_is_lint_clean_and_is_described(probe_module):
    test_file = ROOT / "tests" / "modules" / f"test_{PROBE_SNAKE}.py"
    module_file = ROOT / "oblique" / "modules" / "generative" / f"{PROBE_SNAKE}.py"

    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)],
        cwd=ROOT,
        env=_env(),
        capture_output=True,
        text=True,
    )
    assert tests.returncode == 0, tests.stdout + tests.stderr

    lint = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--config", str(ROOT / "pyproject.toml"), module_file, test_file],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert lint.returncode == 0, lint.stdout + lint.stderr

    described = subprocess.run(
        [sys.executable, "-m", "oblique.cli", "describe", PROBE],
        cwd=ROOT,
        env=_env(),
        capture_output=True,
        text=True,
    )
    assert described.returncode == 0, described.stderr
    assert f"Name: {PROBE}" in described.stdout
    assert "Category: generative" in described.stdout
