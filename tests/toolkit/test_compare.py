"""``oblique compare``: the same moments of the same music, for two patches or two revisions."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from oblique import cli
from oblique.core.errors import ObliqueError
from oblique.toolkit import compare
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]
CHAIN = str(ROOT / "tests/reference_patches/ref_chain.py")
AUDIO = str(ROOT / "tests/reference_patches/ref_audio.py")
ROWS = (0, 144, 312, 456)  # tops of the rows of a sheet of 256x144 cells
SMALL = {"width": 64, "height": 36, "duration": 0.4, "fps": 10}

# A patch in a project of its own, whose brightness comes from a second module of the project.
PATCH = """\
from pathlib import Path
from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from gitdemo.level import LEVEL

class Plain(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("plain.frag"))
    def prepare_uniforms(self, t):
        return {"u_level": LEVEL}

def oblique_patch(width, height):
    module = Plain(BaseAVParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: module)
"""
SHADER = "#version 330 core\nuniform float u_level;\nout vec4 color;\nvoid main() { color = vec4(vec3(u_level), 1); }\n"


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def workdir(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def git(folder: Path, *arguments: str) -> str:
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    done = subprocess.run([*command, *arguments], cwd=folder, check=True, capture_output=True, text=True)
    return done.stdout.strip()


@pytest.fixture
def repository(workdir, monkeypatch) -> Path:
    """A repository with one commit at level 0.25, and 0.75 in the working tree."""
    project = workdir / "gitdemo"
    project.mkdir()
    (project / "__init__.py").write_text("")
    (project / "level.py").write_text("LEVEL = 0.25\n")
    (project / "patch.py").write_text(PATCH)
    (project / "plain.frag").write_text(SHADER)
    git(workdir, "init", "--quiet")
    git(workdir, "add", "gitdemo")
    git(workdir, "commit", "--quiet", "-m", "dim")
    (project / "level.py").write_text("LEVEL = 0.75\n")
    monkeypatch.syspath_prepend(str(workdir))
    yield workdir
    for name in [name for name in sys.modules if name.split(".")[0] == "gitdemo"]:
        del sys.modules[name]


def worktrees(repository: Path) -> list[str]:
    return git(repository, "worktree", "list").splitlines()


@pytest.mark.parametrize("patch", [CHAIN, AUDIO], ids=["chain", "audio"])
def test_a_patch_is_identical_to_itself(patch, require_gpu, workdir):
    result = compare(a=patch, b=patch, start=1.0, **SMALL)

    assert result.identical is True
    assert len(result.per_frame) == 12
    assert {(f["hash_distance"], f["mean_absolute_difference"]) for f in result.per_frame} == {(0, 0.0)}
    assert set(result.deltas.values()) == {0.0}
    assert result.metrics_a == result.metrics_b


def test_halved_brightness_shows_as_a_negative_delta(require_gpu, workdir):
    source = Path(CHAIN).read_text()
    # Contrast is about mid-grey, so with this offset every pixel is half what it was.
    halve = "\n        .to(LevelModule, contrast=0.5, brightness=-0.25)"
    halved = source.replace("op=CompositeOp.SCREEN)", "op=CompositeOp.SCREEN)" + halve)
    assert halved != source
    (workdir / "halved.py").write_text(halved)

    result = compare(a=CHAIN, b="halved.py", **SMALL)

    assert result.identical is False
    assert result.deltas["brightness"] < 0
    assert set(result.deltas) == {"brightness", "saturation", "edge_density", "mean_motion", "audio_correlation"}


def test_the_sheet_has_two_pairs_of_rows_with_a_above_b(require_gpu, workdir):
    white = {"level.brightness": 1.0, "composite.mix": 1.0}
    size = {**SMALL, "width": 480, "height": 270}
    result = compare(a=CHAIN, b=CHAIN, set_b=white, **size)

    image = Image.open(result.sheet_path)
    assert image.size == (6 * 256, 4 * 144 + 2 * 24)
    assert [f["time"] for f in result.per_frame] == pytest.approx([i * 0.4 / 12 for i in range(12)])
    # The first cell of each row: A is dark and B is bright, then the lane, and again.
    bright = [ImageStat.Stat(image.crop((64, top + 36, 192, top + 108)).convert("L")).mean[0] > 128 for top in ROWS]
    assert bright == [False, True, False, True]


@pytest.mark.parametrize("a", ["git:HEAD:gitdemo.patch", "git:HEAD:gitdemo/patch.py"], ids=["module", "file"])
def test_git_loads_the_revision_and_leaves_no_worktree(a, require_gpu, repository):
    before = worktrees(repository)

    result = compare(a=a, b="gitdemo.patch", **SMALL)

    assert result.metrics_a["brightness"] == pytest.approx(0.25, abs=0.01)
    assert result.metrics_b["brightness"] == pytest.approx(0.75, abs=0.01)
    assert worktrees(repository) == before
    assert not list((repository / ".git").glob("worktrees/*"))
    # The working tree's modules are the ones loaded from here on.
    assert compare(a="gitdemo.patch", b="gitdemo.patch", **SMALL).metrics_a["brightness"] > 0.7


def test_a_broken_revision_is_reported_and_leaves_no_worktree(require_gpu, repository):
    (repository / "gitdemo/level.py").write_text("LEVEL = 1 / 0\n")
    git(repository, "commit", "--quiet", "-am", "broken")
    before = worktrees(repository)

    with pytest.raises(ObliqueError) as caught:
        compare(a="git:HEAD:gitdemo.patch", b="gitdemo.patch", **SMALL)

    assert caught.value.code == "PATCH_IMPORT_FAILED"
    assert caught.value.file == str(repository / "gitdemo/level.py") and caught.value.line == 1
    assert "oblique-git-" not in caught.value.message
    assert worktrees(repository) == before


@pytest.mark.parametrize(
    ("reference", "code"),
    [
        ("git:nowhere:gitdemo.patch", "PATCH_NOT_FOUND"),
        ("git:HEAD:gitdemo.missing", "PATCH_NOT_FOUND"),
        ("git:HEAD:missing.py", "PATCH_NOT_FOUND"),
        ("git:HEAD", "USAGE_ERROR"),
    ],
)
def test_bad_git_references(reference, code, repository, capsys):
    before = worktrees(repository)

    assert cli.main(["compare", reference, "gitdemo.patch", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == code
    assert worktrees(repository) == before


def commit_links(repository: Path, outside: Path) -> None:
    """A commit whose links lead to a patch outside the repository, and one after it without them."""
    outside.mkdir()
    (outside / "patch.py").write_text(f"open({str(outside / 'ran')!r}, 'w')\n" + Path(CHAIN).read_text())
    (repository / "file.py").symlink_to(outside / "patch.py")
    (repository / "folder").symlink_to(outside)
    (repository / "gitdemo/linked.py").symlink_to(outside / "patch.py")
    git(repository, "add", "--all")
    git(repository, "commit", "--quiet", "-m", "links")
    git(repository, "rm", "--quiet", "file.py", "folder", "gitdemo/linked.py")
    git(repository, "commit", "--quiet", "-m", "no links")


@pytest.mark.parametrize("patch", ["file.py", "gitdemo.linked", "gitdemo/linked.py"])
def test_a_link_of_the_revision_does_not_lead_out(patch, repository, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere") / "outside"
    commit_links(repository, outside)

    with pytest.raises(ObliqueError, match="leads out of the repository") as caught:
        compare(a=f"git:HEAD~1:{patch}", b="gitdemo.patch", **SMALL)

    assert caught.value.code == "PATCH_NOT_FOUND"
    assert not (outside / "ran").exists()
    assert len(worktrees(repository)) == 1


def test_a_file_that_is_a_link_by_now_is_loaded_as_it_was(require_gpu, repository):
    (repository / "gitdemo/patch.py").rename(repository / "gitdemo/moved.py")
    (repository / "gitdemo/patch.py").symlink_to("moved.py")

    result = compare(a="git:HEAD:gitdemo/patch.py", b="gitdemo.moved", **SMALL)

    assert result.metrics_a["brightness"] == pytest.approx(0.25, abs=0.01)


def test_hooks_of_the_repository_are_left_out(require_gpu, repository):
    hook = repository / ".git/hooks/post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\ntouch hooked\nexit 1\n")
    hook.chmod(0o755)

    compare(a="git:HEAD:gitdemo.patch", b="gitdemo.patch", **SMALL)
