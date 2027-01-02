"""The tools that list and describe the registered modules."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path

from oblique.core.errors import ObliqueError
from oblique.core.paths import bundled_doc
from oblique.core.registry import ModuleSpec, ParamSpec
from oblique.toolkit.params import ParamInfo, ParamList
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result


@dataclass
class Place:
    """One module of a patch, as a path such as ``projects/my_patch/patch.py#grade`` names it."""

    path: str
    name: str  # the first part of the keys of its values
    code: list[str]  # file:line of the patch's code that makes it, then of what calls that
    fed_by: list[str]  # the modules it takes pictures from
    values: list[ParamInfo]
    changed: str  # how the page of 'oblique path' shows it other than the code has it, or nothing

    def lines(self) -> list[str]:
        made = " from ".join(self.code) or "(not known)"
        parts = [f"Path: {self.path}", f"Made at: {made}", f"Fed by: {', '.join(self.fed_by) or '(no module)'}"]
        if self.changed:
            parts.append(f"Changed on the page: {self.changed}")
        return [*parts, "Values:", ParamList(self.values).summary(), ""]


@dataclass
class ModuleInfo(ModuleSpec, Result):
    """Everything the registry knows about one module."""

    place: Place | None = None  # in the patch, if it was asked for by path
    preview: ImagePath | None = None  # its picture in the catalogue, from describe_module

    def summary(self) -> str:
        lines = self.place.lines() if self.place else []
        lines += [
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
    """Describe one module of the library, or of a patch: then also the lines that make it, and its values.

    The values are those of the files. What was set in a running show is in live_get_params, under the same keys.

    Args:
        module_name: Class name of the module, for example FeedbackModule. Upper and lower case are the same.
            Or the path of a module in a patch, as the page of 'oblique path' copies it: the patch and the
            module's name, for example projects/studies/skin.py#bone.
    """
    from oblique.core.registry import discover_modules

    if "#" in module_name:
        return _describe_place(module_name)
    specs = {name.lower(): spec for name, spec in discover_modules().items()}
    spec = specs.get(module_name.lower())
    if spec is None:
        raise ObliqueError(
            "MODULE_UNKNOWN",
            f"unknown module '{module_name}'",
            "run 'oblique list-modules' to view available module names",
        )
    return ModuleInfo(**vars(spec), preview=_preview(spec.name))


def _describe_place(path: str) -> ModuleInfo:
    from oblique.core.edits import standing, wired
    from oblique.core.param_store import ParamStore
    from oblique.core.patch_loader import file_reference, load_patch, unload_patch
    from oblique.core.registry import spec_of
    from oblique.core.sketchbook import patch_path, read_edits
    from oblique.inputs.audio.sources import override

    patch, _, name = path.rpartition("#")
    store = ParamStore()
    unload_patch(patch)
    # Silence instead of the patch's audio, so that no sound card or track is needed.
    with store.rebuild(), override("test:silence"), standing(patch, read_edits(patch_path(patch))[0]):
        loaded = load_patch(patch, 480, 270)
    module = next((each for each in [*loaded.modules, *loaded.left_out] if each.name == name), None)
    if module is None:
        names = sorted({each.name for each in loaded.modules})
        near = get_close_matches(name, names, 3, 0.3) or names
        raise ObliqueError(
            "MODULE_UNKNOWN",
            f"'{patch}' has no module called '{name}'",
            f"It has {', '.join(near)}. Copy the path again from the page, as the code may have changed.",
        )
    changed = ""
    for outcome in loaded.edits:
        if outcome.to is None and name in (outcome.module, *outcome.also):
            changed = "dropped. The code still has it."
        elif outcome.module == name and outcome.to == type(module).__name__ != outcome.was:
            changed = f"{outcome.to} instead of {outcome.was}, which the code still has."
    entries = [entry for group in (module.param_entries or {}).values() for entry in group]
    place = Place(
        path=f"{file_reference(loaded)}#{name}",
        name=name,
        code=[f"{_from_here(file)}:{line}" for file, line in module.made_at],
        fed_by=[source.name for _, source in wired(module)],
        values=[ParamInfo.of(entry) for entry in entries],
        changed=changed,
    )
    return ModuleInfo(**vars(spec_of(type(module))), place=place, preview=_preview(type(module).__name__))


def _from_here(file: str) -> str:
    path = Path(file)
    return str(path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path)


def _preview(name: str) -> ImagePath | None:
    """The module's picture in docs/catalog, of the working directory or else of Oblique's own docs."""
    for folder in (Path("docs/catalog"), bundled_doc("catalog")):
        picture = (folder / f"{name}.png").resolve()
        if picture.is_file():
            return ImagePath(picture)
    return None
