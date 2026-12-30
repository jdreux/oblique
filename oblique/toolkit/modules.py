"""The tools that list and describe the registered modules."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from oblique.core.errors import ObliqueError
from oblique.core.paths import bundled_doc
from oblique.core.registry import ModuleSpec, ParamSpec
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result


@dataclass
class ModuleInfo(ModuleSpec, Result):
    """Everything the registry knows about one module."""

    preview: ImagePath | None = None  # its picture in the catalogue, from describe_module

    def summary(self) -> str:
        lines = [
            f"Name: {self.name}",
            f"Category: {self.category}",
            f"Class: {self.module_class}",
            f"Shader: {self.shader_path}",
            f"Cost: {self.cost_hint}",
            f"Output: {self.output}",
            f"Tags: {', '.join(self.tags)}",
            f"Inputs: {', '.join(self.inputs) or '(none)'}",
            f"Outputs: {', '.join(self.outputs) or '(none)'}",
            f"Description: {self.description}",
            "Parameters:",
        ]
        lines += [_param_line(param) for param in self.params] or ["  (none)"]
        if self.example:
            lines += ["Example:", self.example]
        if self.preview:
            lines.append(f"Preview: {self.preview}")
        return "\n".join(lines)


def _param_line(param: ParamSpec) -> str:
    pieces = [param.type]
    if param.min is not None or param.max is not None:
        pieces.append(f"range={param.min}..{param.max}{f' {param.unit}' if param.unit else ''}")
    if param.default is not None:
        pieces.append(f"default={param.default}")
    if param.description:
        pieces.append(param.description)
    return f"  - {param.name}: {' | '.join(pieces)}"


@dataclass
class ModuleList(Result):
    modules: list[ModuleInfo]

    def summary(self) -> str:
        if not self.modules:
            return "No modules found."
        rows = [("Name", "Category", "Description")]
        rows += [(module.name, module.category, module.description) for module in self.modules]
        name_width, category_width = (max(len(row[column]) for row in rows) for column in (0, 1))
        rows.insert(1, ("-" * name_width, "-" * category_width, "-" * len("Description")))
        return "\n".join(f"{name:<{name_width}}  {category:<{category_width}}  {text}" for name, category, text in rows)


@tool("list_modules", "List the available visual modules.", cli="list-modules")
def list_modules(*, tag: list[str] | None = None, category: str | None = None, all: bool = False) -> ModuleList:
    """List the modules a patch can be built from, with their parameters.

    Args:
        tag: Only modules with this tag. With several tags, only modules that have them all.
        category: Only modules of this category, for example effects.
        all: Also the experimental modules, which are left out otherwise.
    """
    from oblique.core.registry import discover_modules, search_modules

    discover_modules()
    specs = search_modules(tags=tag, category=category, include_experimental=all)
    return ModuleList([ModuleInfo(**vars(spec)) for spec in specs])


@tool("describe_module", "Show everything about one module: parameters, inputs and shader.", cli="describe")
def describe_module(*, module_name: str) -> ModuleInfo:
    """Describe one module.

    Args:
        module_name: Class name of the module, for example FeedbackModule. Upper and lower case are the same.
    """
    from oblique.core.registry import discover_modules

    specs = {name.lower(): spec for name, spec in discover_modules().items()}
    spec = specs.get(module_name.lower())
    if spec is None:
        raise ObliqueError(
            "MODULE_UNKNOWN",
            f"unknown module '{module_name}'",
            "run 'oblique list-modules' to view available module names",
        )
    return ModuleInfo(**vars(spec), preview=_preview(spec.name))


def _preview(name: str) -> ImagePath | None:
    """The module's picture in docs/catalog, of the working directory or else of Oblique's own docs."""
    for folder in (Path("docs/catalog"), bundled_doc("catalog")):
        picture = (folder / f"{name}.png").resolve()
        if picture.is_file():
            return ImagePath(picture)
    return None
