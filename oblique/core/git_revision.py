"""Load a patch as it was at a git revision, written ``git:<rev>:<patch>``.

The revision is checked out into a temporary worktree, which is removed afterwards. While it is
open, the project's own Python files are imported from it. The engine and the built-in modules
under ``oblique/`` are the ones that are running, and the working directory does not change.
"""

from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

from oblique.core.errors import ObliqueError
from oblique.core.patch_loader import parse_patch_reference

PREFIX = "git:"
_ENGINE = Path(__file__).resolve().parents[1]  # the oblique package, which is never swapped


@contextmanager
def checkout(ref: str) -> Iterator[str]:
    """Yield a patch reference that loads *ref*. One without ``git:`` is yielded as it is.

    The reference is only good inside the block. An error raised inside it names the file in the
    working tree and the revision, not the temporary copy.
    """
    if not ref.startswith(PREFIX):
        yield ref
        return

    revision, _, patch = ref[len(PREFIX) :].partition(":")
    if not revision or not patch:
        raise ObliqueError("USAGE_ERROR", f"Expected git:<rev>:<patch>, got '{ref}'.")
    root = Path(_git("rev-parse", "--show-toplevel", hint="Run inside the patch's git repository.")).resolve()
    commit = _git(
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{revision}^{{commit}}",
        hint=f"'{revision}' is not a commit of this repository. 'git log --oneline' lists them.",
    )

    folder = Path(tempfile.mkdtemp(prefix="oblique-git-")).resolve()
    tree = folder / "tree"
    try:
        _git("worktree", "add", "--detach", "--quiet", str(tree), commit)
        local = _local_reference(patch, root, tree, revision)
        try:
            with _imports_from(root, tree):
                yield local
        except ObliqueError as err:
            _name_working_tree(err, root, tree, revision)
            raise
    finally:
        try:
            if tree.exists():
                _git("worktree", "remove", "--force", str(tree))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def _git(*arguments: str, hint: str = "") -> str:
    try:
        done = subprocess.run(["git", *arguments], capture_output=True, text=True)
    except OSError as exc:
        raise ObliqueError("MISSING_DEPENDENCY", f"git cannot be run: {exc}", "Install git.") from exc
    if done.returncode:
        reason = done.stderr.strip() or f"exit {done.returncode}"
        raise ObliqueError("PATCH_NOT_FOUND", f"git {arguments[0]} failed: {reason}", hint)
    return done.stdout.strip()


def _local_reference(patch: str, root: Path, tree: Path, revision: str) -> str:
    """*patch* pointed at the worktree *tree*. A file or module that is not in it is refused."""
    parsed = parse_patch_reference(patch)
    if parsed.kind == "file":
        source = Path(parsed.source)
        if not source.is_relative_to(root):
            raise ObliqueError("PATCH_NOT_FOUND", f"'{source}' is outside the repository '{root}'.")
        copy = tree / source.relative_to(root)
        if copy.is_file():
            return f"{copy}:{parsed.function_name}"
    else:
        parts = parsed.module_name.split(".")
        if parts[0] == _ENGINE.name:
            raise ObliqueError(
                "USAGE_ERROR",
                f"git: loads the project's patches, not '{parsed.module_name}' of the running engine.",
            )
        for base in _bases(root, tree):
            module = base.joinpath(*parts)
            if module.with_suffix(".py").is_file() or module.is_dir():
                return patch
    raise ObliqueError(
        "PATCH_NOT_FOUND", f"'{patch}' is not in revision '{revision}'.", "Commit it, or check the path."
    )


def _bases(root: Path, tree: Path) -> list[Path]:
    """The folders of the worktree that modules are imported from: the current one, then the top."""
    here = Path.cwd().resolve()
    inside = [tree / here.relative_to(root)] if here != root and here.is_relative_to(root) else []
    return [*inside, tree]


def _belongs_to(path: str, root: Path) -> bool:
    """Whether *path* is the project's own: under *root*, and not the engine or an installed package."""
    resolved = Path(path or ".").resolve()
    installed = {"site-packages", "dist-packages"} & set(resolved.parts)
    environment = Path(sys.prefix).resolve()
    return (
        resolved.is_relative_to(root)
        and not installed
        and not resolved.is_relative_to(_ENGINE)
        and not (environment != root and resolved.is_relative_to(environment))
    )


def _modules_under(root: Path) -> dict[str, ModuleType]:
    found = {}
    for name, module in list(sys.modules.items()):
        if name == "__main__" or name.split(".")[0] == _ENGINE.name:
            continue
        file = getattr(module, "__file__", None)
        places = [file] if file else list(getattr(module, "__path__", []))
        if any(_belongs_to(place, root) for place in places):
            found[name] = module
    return found


@contextmanager
def _imports_from(root: Path, tree: Path) -> Iterator[None]:
    """Import the project's modules from *tree* instead of *root*, then put everything back."""
    saved = _modules_under(root)
    for name in saved:
        del sys.modules[name]
    path = list(sys.path)
    others = [entry for entry in path if not _belongs_to(entry, root)]
    sys.path[:] = [*(str(base) for base in _bases(root, tree)), *others]
    importlib.invalidate_caches()
    try:
        yield
    finally:
        for name in _modules_under(tree):
            del sys.modules[name]
        sys.modules.update(saved)
        sys.path[:] = path
        importlib.invalidate_caches()


def _name_working_tree(err: ObliqueError, root: Path, tree: Path, revision: str) -> None:
    """Replace the temporary paths in *err*, which are gone by the time it is read."""
    err.message = f"At revision '{revision}': {err.message.replace(str(tree), str(root))}"
    err.args = (err.message,)
    if err.file is not None:
        err.file = err.file.replace(str(tree), str(root))
