"""Load a patch from its reference, and report a failure with the file and line to fix.

A patch reference is ``package.module``, ``package.module:function``, or the path of a ``.py``
file with an optional ``:function``. The default function is ``oblique_patch``.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import inspect
import re
import sys
import sysconfig
import traceback
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from oblique.core.building import recording
from oblique.core.edits import Edit, Outcome, apply_edits, standing_edits, standing_values
from oblique.core.errors import ObliqueError
from oblique.core.logger import warning
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.param_store import active_store
from oblique.inputs.audio.sources import AudioDeviceError

if TYPE_CHECKING:
    from oblique.inputs.base_input import BaseInput
    from oblique.modules.core.base_av_module import BaseAVModule

DEFAULT_FUNCTION = "oblique_patch"
_FILE_PREFIX = "oblique_patch_"
_STDLIB = tuple({Path(sysconfig.get_path(name)).resolve() for name in ("stdlib", "platstdlib")})


@dataclass
class PatchReference:
    """A parsed patch reference. ``source`` is the module name or the absolute file path."""

    module_name: str
    function_name: str
    kind: str  # either "module" or "file"
    source: str


@dataclass
class LoadedPatch:
    """A built patch, the module that defines it, its reference, its file, and what it built."""

    patch: ObliquePatch
    module: ModuleType
    ref: str
    file: Path
    inputs: list[BaseInput] = field(default_factory=list)
    modules: list[BaseAVModule] = field(default_factory=list)
    edits: list[Outcome] = field(default_factory=list)  # of what was changed after the code had built it
    left_out: list[BaseAVModule] = field(default_factory=list)  # by those


def sanitize_module_name(path: Path) -> str:
    """A module name for a patch file, the same for the same path in every process."""
    digest = hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:10]
    stem = re.sub(r"\W+", "_", path.stem)
    return f"{_FILE_PREFIX}{stem}_{digest}"


def parse_patch_reference(raw: str) -> PatchReference:
    """Parse a patch reference. Nothing is imported."""
    target, colon, function = raw.rpartition(":")
    if not colon:
        target, function = raw, DEFAULT_FUNCTION

    path = Path(target)
    if path.suffix == ".py":
        path = path.resolve()
        return PatchReference(sanitize_module_name(path), function, "file", str(path))

    module_name = target.replace("/", ".")
    return PatchReference(module_name, function, "module", module_name)


def file_reference(loaded: LoadedPatch) -> str:
    """The reference of *loaded* by its file, relative to the working directory if it is inside it."""
    file, function = loaded.file, parse_patch_reference(loaded.ref).function_name
    if file.is_relative_to(Path.cwd()):
        file = file.relative_to(Path.cwd())
    return str(file) if function == DEFAULT_FUNCTION else f"{file}:{function}"


def load_patch(
    ref: str, width: int, height: int, running: Sequence[BaseInput] = (), edits: Sequence[Edit] | None = None
) -> LoadedPatch:
    """Import the patch *ref* names and call its factory with *width* and *height*.

    A file is executed again on every call. A module is imported once; see :func:`unload_patch`.
    The patch gets the *running* inputs it asks for again, as they are. If loading fails, the inputs
    it did build are stopped. Then *edits* are made in it, by default those that stand for *ref*
    (:func:`oblique.core.edits.standing`).

    Raises :class:`~oblique.core.errors.ObliqueError` with a ``PATCH_*`` code, or the error the
    patch raised if it already is one, such as ``MEDIA_NOT_FOUND``.
    """
    with recording(running) as built:
        try:
            patch, module, file = _build(parse_patch_reference(ref), width, height)
            wanted = standing_edits(ref) if edits is None else edits
            outcomes, left_out = apply_edits(patch, built.modules, wanted)
            store = active_store()
            if store is not None:
                store.make_room(standing_values(ref))
            patch.file, patch.modules = file, built.modules
        except BaseException:  # sys.exit() in a patch too
            stop_inputs(item for item in built.inputs if item not in built.reused)
            raise
    return LoadedPatch(patch, module, ref, file, built.inputs, built.modules, outcomes, left_out)


def stop_inputs(inputs: Iterable[BaseInput]) -> None:
    """
    Stop *inputs*, logging those that cannot be, such as a device that was unplugged.

    One that shows channels of a device leaves that to the device, which is an input too.
    """
    for item in inputs:
        if hasattr(item, "from_device"):
            continue
        try:
            item.stop()
        except Exception as exc:
            warning(f"Stopping the input '{item.device_name}' failed: {exc}")


def _build(reference: PatchReference, width: int, height: int) -> tuple[ObliquePatch, ModuleType, Path]:
    module = load_module(reference)
    file = Path(module.__file__).resolve() if module.__file__ else Path()

    factory = getattr(module, reference.function_name, None)
    if not callable(factory):
        raise _factory_missing(reference, module, file)

    try:
        patch = factory(width, height)
    except AudioDeviceError:
        raise  # not a fault of the patch
    except ObliqueError as exc:
        if exc.file is None:
            exc.file, exc.line = _line_in_file(exc, file)
        raise
    except Exception as exc:
        raise _patch_error("PATCH_FACTORY_FAILED", reference, exc, _def_location(factory)) from exc
    if patch is None:
        where, line = _def_location(factory)
        raise ObliqueError(
            "PATCH_FACTORY_FAILED",
            f"'{reference.function_name}' returned None instead of an ObliquePatch.",
            "Return the ObliquePatch from the factory.",
            where,
            line,
        )
    return patch, module, file


def load_module(reference: PatchReference) -> ModuleType:
    """Import the module of *reference* without calling its factory."""
    if reference.kind == "file":
        return _load_file(reference)

    name = reference.module_name
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        missing = exc.name or ""
        if missing == name or name.startswith(f"{missing}."):
            raise ObliqueError(
                "PATCH_NOT_FOUND",
                f"Patch module '{name}' was not found.",
                "Ensure the module is on PYTHONPATH or give the path of a .py file.",
            ) from exc
        raise _patch_error("PATCH_IMPORT_FAILED", reference, exc) from exc
    except ObliqueError:
        raise
    except Exception as exc:
        raise _patch_error("PATCH_IMPORT_FAILED", reference, exc) from exc


def unload_patch(ref: str) -> None:
    """Forget the imported module of *ref*, so that the next load reads its file again."""
    sys.modules.pop(parse_patch_reference(ref).module_name, None)


def _load_file(reference: PatchReference) -> ModuleType:
    path = Path(reference.source)
    if not path.is_file():
        raise ObliqueError(
            "PATCH_NOT_FOUND",
            f"Patch file '{path}' was not found.",
            "Check the path; it is relative to the working directory.",
        )
    name = reference.module_name
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None  # a .py path always has a spec
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        # Compiled here, not by the import system, so an edited file never meets stale bytecode.
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    except ObliqueError as exc:
        sys.modules.pop(name, None)
        if exc.file is None:
            exc.file, exc.line = _line_in_file(exc, path)
        raise
    except Exception as exc:
        sys.modules.pop(name, None)
        raise _patch_error("PATCH_IMPORT_FAILED", reference, exc, (str(path), None)) from exc
    return module


def is_stdlib(filename: str) -> bool:
    """Whether *filename* is a file of Python itself, or code without a file."""
    if filename.startswith("<"):
        return True
    path = Path(filename).resolve()
    if {"site-packages", "dist-packages"} & set(path.parts):
        return False
    return any(path.is_relative_to(root) for root in _STDLIB)


def author_location(exc: BaseException) -> tuple[str | None, int | None]:
    """File and line of the innermost traceback frame outside the standard library and this loader."""
    if isinstance(exc, SyntaxError) and exc.filename:
        return exc.filename, exc.lineno
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        if frame.filename != __file__ and not is_stdlib(frame.filename):
            return frame.filename, frame.lineno
    return None, None


def _line_in_file(exc: BaseException, path: Path) -> tuple[str | None, int | None]:
    """The innermost line of *path* that led to *exc*."""
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        if Path(frame.filename) == path:
            return str(path), frame.lineno
    return None, None


def _def_location(factory: object) -> tuple[str | None, int | None]:
    code = getattr(inspect.unwrap(factory), "__code__", None)  # type: ignore[arg-type]
    return (None, None) if code is None else (code.co_filename, code.co_firstlineno)


def _patch_error(
    code: str,
    reference: PatchReference,
    exc: Exception,
    fallback: tuple[str | None, int | None] = (None, None),
) -> ObliqueError:
    file, line = author_location(exc)
    if file is None:
        file, line = fallback
    what = "Importing" if code == "PATCH_IMPORT_FAILED" else f"'{reference.function_name}' in"
    verb = "failed" if code == "PATCH_IMPORT_FAILED" else "raised"
    reason = exc.msg if isinstance(exc, SyntaxError) else str(exc)
    return ObliqueError(
        code,
        f"{what} '{reference.source}' {verb}: {type(exc).__name__}: {reason}",
        "Fix the line shown; --debug prints the traceback.",
        file,
        line,
        {"exception": type(exc).__name__},
    )


def _factory_missing(reference: PatchReference, module: ModuleType, file: Path) -> ObliqueError:
    public = {name: value for name, value in vars(module).items() if not name.startswith("_") and callable(value)}
    own = [n for n, v in public.items() if getattr(v, "__module__", None) == module.__name__]
    names = sorted(own or public)
    listed = ", ".join(names) if names else "(none)"
    return ObliqueError(
        "PATCH_FACTORY_MISSING",
        f"Patch function '{reference.function_name}' was not found in '{reference.source}'. "
        f"It has these callables: {listed}.",
        f"Define {reference.function_name}(width, height), or name one with module:function.",
        file if module.__file__ else None,
        details={"callables": names},
    )
