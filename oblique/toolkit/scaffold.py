"""``oblique new``: a patch or a module that starts from files which already pass the checks.

The templates are in ``oblique/assets/templates/``. Each is filled in with :class:`string.Template`,
and no file that exists is ever overwritten.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Literal

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result

TEMPLATES = Path(__file__).resolve().parents[1] / "assets" / "templates"
PATCH_TEMPLATES = ("basic", "audio", "elektron", "feedback")
CATEGORY_WITH_TEXTURE = "effects"  # modules of this category take the texture of the module before them
_PATCH_NAME = re.compile(r"[a-z][a-z0-9_]*")
_CLASS_NAME = re.compile(r"[A-Z][A-Za-z0-9]*")
_CATEGORY = re.compile(r"[a-z][a-z0-9_]*")
_DESCRIPTIONS = {
    "source": "Concentric rings that move with time.",
    "effect": "A sideways wave through the input picture.",
}


@dataclass
class ScaffoldResult(Result):
    """The files that were written, and the command that checks them."""

    kind: Literal["patch", "module"]
    name: str
    files: list[str]
    next_step: str

    def summary(self) -> str:
        lines = [f"Wrote {self.kind} {self.name}:"]
        lines += [f"  {path}" for path in self.files]
        lines.append(f"Next: {self.next_step}")
        return "\n".join(lines)


@tool("scaffold", "Make a patch or a module from a template that already passes the checks.", cli="new")
def scaffold(
    *,
    kind: Literal["patch", "module"],
    name: str,
    category: str | None = None,
    template: str = "basic",
    dest: str | None = None,
) -> ScaffoldResult:
    """Write the files of a new patch or module. Existing files are never overwritten.

    A patch goes to projects/<name>/ with __init__.py, patch.py and README.md. A module goes to
    oblique/modules/<category>/<snake_name>.py, with its shader in shaders/ and a test in
    tests/modules/test_<snake_name>.py. Both are made under *dest*.

    Args:
        kind: What to make: a patch, or a module (a visual unit of the registry).
        name: A patch name in snake case, such as my_patch; or a module class name in CamelCase, such as Halo.
        category: The folder of the module under oblique/modules, such as effects or generative. Needed for a module.
        template: For a patch: basic (one module), audio (follows the music), elektron (follows a machine's
            tracks) or feedback (trails).
        dest: The folder that holds projects/, oblique/ and tests/. The working directory when not given.
    """
    root = Path(dest) if dest else Path.cwd()
    if kind == "patch":
        return _patch(name, template, root)
    if template != "basic":
        raise ObliqueError("USAGE_ERROR", f"A module has one template, not '{template}'.", "Leave template out.")
    if not category or not _CATEGORY.fullmatch(category):
        raise ObliqueError("USAGE_ERROR", f"A module needs a category in snake case, got {category!r}.")
    return _module(name, category, root)


def _patch(name: str, template: str, root: Path) -> ScaffoldResult:
    if not _PATCH_NAME.fullmatch(name):
        raise ObliqueError("USAGE_ERROR", f"A patch name is snake case, such as my_patch, got {name!r}.")
    if template not in PATCH_TEMPLATES:
        choices = ", ".join(PATCH_TEMPLATES)
        raise ObliqueError("USAGE_ERROR", f"Unknown template '{template}'.", f"Use one of: {choices}.")
    folder = root / "projects" / name
    values = {"name": name, "template": template}
    files = {
        folder / "__init__.py": _fill("patch/__init__.py.tmpl", values),
        folder / "patch.py": _fill(f"patch/{template}.py.tmpl", values),
        folder / "README.md": _fill("patch/README.md.tmpl", values),
    }
    _write(files)
    return ScaffoldResult("patch", name, [str(path) for path in files], f"oblique check projects.{name}.patch")


def _module(name: str, category: str, root: Path) -> ScaffoldResult:
    if not _CLASS_NAME.fullmatch(name):
        raise ObliqueError("USAGE_ERROR", f"A module class name is CamelCase, such as Halo, got {name!r}.")
    snake = _snake(name)
    variant = "effect" if category == CATEGORY_WITH_TEXTURE else "source"
    values = {
        "Name": name,
        "name": snake,
        "snake": snake,
        "category": category,
        "description": _DESCRIPTIONS[variant],
        "texture_args": ", input_texture=None" if variant == "effect" else "",
    }
    module_path = root / "oblique" / "modules" / category / f"{snake}.py"
    shader_path = root / "oblique" / "modules" / category / "shaders" / f"{snake}.frag"
    test_path = root / "tests" / "modules" / f"test_{snake}.py"
    files = {
        module_path: _fill(f"module/{variant}.py.tmpl", values),
        shader_path: _fill(f"module/{variant}.frag.tmpl", values),
        test_path: _fill("module/test.py.tmpl", values),
    }
    _write(files)
    return ScaffoldResult("module", name, [str(path) for path in files], f"oblique describe {name}")


def _snake(name: str) -> str:
    """CamelCase to snake_case: CircleEcho to circle_echo, and ABCd to abc_d."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", spaced).lower()


def _fill(template: str, values: dict[str, str]) -> str:
    return Template((TEMPLATES / template).read_text(encoding="utf-8")).substitute(values)


def _write(files: dict[Path, str]) -> None:
    """Write every file, or none: a file that exists stops the whole scaffold before anything is written."""
    for path in files:
        if path.exists():
            message = f"{path} already exists; it is never overwritten."
            raise ObliqueError("USAGE_ERROR", message, "Choose another name.")
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
