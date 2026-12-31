"""The table of tools, and what is derived from it: command-line parsers and JSON Schemas.

A tool is a function with keyword-only, type-hinted parameters, a docstring with an ``Args:``
section, and a :class:`~oblique.toolkit.results.Result` as its return value::

    @tool("render_frame", "Render one frame of a patch.", cli="render")
    def render_frame(*, patch: str, t: float = 0.0) -> FrameResult:
        '''Longer explanation.

        Args:
            t: Time in seconds.
        '''

Parameters can be ``str``, ``int``, ``float``, ``bool``, ``list[str]``, ``dict[str, float]``,
``Literal`` and any of these ``| None``. On the command line ``patch`` and parameters without a
default are positional; the rest are options, with ``--no-<name>`` for a bool that is on by default,
a repeatable option for a list, and a repeatable ``key=value`` for a dict.

A call from an agent has limits: :data:`LIMITS` on single numbers, which are in the schemas, and
:func:`check_limits` on what they add up to. The command line has none, as Ctrl-C ends a command.
"""

from __future__ import annotations

import argparse
import inspect
import re
import types
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar, Union, get_args, get_origin, get_type_hints

from oblique.core.errors import ObliqueError, collect_warnings
from oblique.toolkit.results import Result
from oblique.toolkit.time_limit import TimeLimit

Function = TypeVar("Function", bound=Callable[..., Result])

# Parameters that mean the same in every render tool. An ``Args:`` entry overrides the text.
SHARED_DOCS = {
    "patch": "Patch: package.module, package.module:function, or the path of a .py file with an optional :function.",
    "width": "Frame width in pixels.",
    "height": "Frame height in pixels.",
    "fps": "Frames per second of patch time.",
    "audio": "Audio that replaces the patch's file and device inputs: test:groove, test:phrases, test:click120, "
    "test:silence, test:sweep, a WAV/FLAC/AIFF/OGG path, or patch for the patch's own.",
    "seed": "Seed of the patch's random numbers.",
    "set": "Values to set for the run, by key. 'oblique params <patch>' lists the keys and ranges. A value the "
    "patch computes for every frame is multiplied by the number instead of replaced.",
    "params": "Path of a JSON file with values to set, an object of key and number. set wins over it.",
    "preset": "Name of a preset in the presets/ folder beside the patch file, whose values are set for the run. "
    "set and params win over it.",
    "scene": "Scene of the patch to render, instead of its initial one.",
    "out_dir": "Folder for the files. A new one under .oblique/out/ in the working directory when not given.",
}
# The least and most of a parameter in an agent's call, wherever a tool has one of that name.
LIMITS: dict[str, tuple[float, float]] = {
    "width": (1, 4096),
    "height": (1, 4096),
    "fps": (1, 120),
    "frames": (1, 3600),
    "duration": (0, 600),
    "warmup": (0, 600),
    "start": (0, 36_000),
    "t": (0, 36_000),
    "columns": (1, 24),
    "rows": (1, 24),
}
MAX_DRAWN = 2e10  # pixels of all frames of a call: ten minutes of 720p at 30 fps, or 160 s of 1080p at 60
MAX_HELD = 1.25e8  # pixels of the frames in memory at once, 16 bytes each: 60 frames of 1080p
_LONGEST_DEFAULT = 60.0  # seconds, when a tool takes the length of the audio
_RESERVED = {"json", "debug", "log_level", "command", "func"}  # the command line's own
_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


@dataclass(frozen=True)
class Param:
    """One parameter of a tool, read from its signature and docstring."""

    name: str
    hint: Any  # without the ``| None``
    optional: bool  # accepts None
    default: Any  # inspect.Parameter.empty when required
    doc: str

    @property
    def required(self) -> bool:
        return self.default is inspect.Parameter.empty

    @property
    def positional(self) -> bool:
        return self.required or self.name == "patch"

    @property
    def flag(self) -> str:
        return ("--no-" if self.default is True else "--") + self.name.replace("_", "-")

    def schema(self) -> dict[str, Any]:
        origin = get_origin(self.hint)
        if origin is Literal:
            choices = list(get_args(self.hint))
            schema: dict[str, Any] = {"type": _JSON_TYPES[type(choices[0])], "enum": choices}
        elif origin is list:
            schema = {"type": "array", "items": {"type": "string"}}
        elif origin is dict:
            schema = {"type": "object", "additionalProperties": {"type": "number"}}
        else:
            schema = {"type": _JSON_TYPES[self.hint]}
        if self.name in LIMITS and self.hint in (int, float):
            schema["minimum"], schema["maximum"] = LIMITS[self.name]
        if self.optional:
            schema["type"] = [schema["type"], "null"]
            if "enum" in schema:
                schema["enum"] = [*schema["enum"], None]
        schema["description"] = self.doc
        if not self.required:
            schema["default"] = self.default
        return schema

    def add_to(self, parser: argparse.ArgumentParser) -> None:
        """Add this parameter to *parser*. One that is not given stays out of the namespace."""
        many = get_origin(self.hint) is list
        options = {"help": self._help(), "default": argparse.SUPPRESS, **self._parsing()}
        if self.positional:
            if many or not self.required:
                options["nargs"] = "+" if many else "?"
            parser.add_argument(self.name, **options)
        else:
            if many:
                options["action"] = "append"
            parser.add_argument(self.flag, dest=self.name, **options)

    def _help(self) -> str:
        shown = not self.required and self.hint is not bool and self.default not in (None, "", [], {})
        return (self.doc + (f" (default: {self.default})" if shown else "")).replace("%", "%%")

    def _parsing(self) -> dict[str, Any]:
        """How argparse reads a value of this type."""
        origin = get_origin(self.hint)
        if self.hint is bool:
            actions = {None: argparse.BooleanOptionalAction, True: "store_false", False: "store_true"}
            return {"action": actions[self.default]}
        if origin is Literal:
            choices = get_args(self.hint)
            return {"type": type(choices[0]), "choices": choices}
        if origin is dict:
            return {"action": KeyValue, "metavar": "KEY=VALUE"}
        return {} if origin is list else {"type": self.hint}


class KeyValue(argparse.Action):
    """Collect repeated ``key=value`` options into one dict of numbers."""

    def __call__(self, parser, namespace, values, option_string=None):  # type: ignore[no-untyped-def]
        key, equals, number = values.partition("=")
        try:
            pair = {key: float(number)}
        except ValueError:
            pair = {}
        if not (key and equals and pair):
            parser.error(f"argument {option_string}: expected key=number, got '{values}'")
        setattr(namespace, self.dest, {**getattr(namespace, self.dest, {}), **pair})


@dataclass(frozen=True)
class Command:
    """A sub-command: a function whose signature is its arguments."""

    name: str
    summary: str
    func: Callable[..., Result]
    params: tuple[Param, ...]

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        for param in self.params:
            param.add_to(parser)

    def arguments(self, namespace: argparse.Namespace) -> dict[str, Any]:
        """The arguments given on the command line. The rest are left to the function's defaults."""
        given = vars(namespace)
        return {param.name: given[param.name] for param in self.params if param.name in given}


@dataclass(frozen=True)
class ToolSpec:
    """One entry of the table. ``cli`` is the name of the command that runs the tool, if any."""

    name: str
    summary: str
    params_schema: dict[str, Any]
    func: Callable[..., Result]
    cli: str | None = None
    mcp: bool = True
    params: tuple[Param, ...] = field(default=(), repr=False)
    holds: Callable[[dict[str, Any]], float] | None = field(default=None, repr=False)


@dataclass
class Outcome:
    """The result of a call and the warnings raised on the way."""

    result: Result
    warnings: list[ObliqueError]

    def envelope(self) -> dict[str, Any]:
        """What ``--json`` prints."""
        return {
            "ok": True,
            "result": self.result.to_dict(),
            "warnings": [warning.to_dict() for warning in self.warnings],
        }


_tools: dict[str, ToolSpec] = {}
_commands: dict[str, Command] = {}


def tool(
    name: str,
    summary: str,
    cli: str | None = None,
    mcp: bool = True,
    holds: Callable[[dict[str, Any]], float] | None = None,
) -> Callable[[Function], Function]:
    """Add the decorated function to the table. The function itself is not changed.

    ``cli`` names its command. Without one the tool has no command. The command is built from the
    signature, unless :func:`command` defines one of that name, which can then serve several tools.

    ``holds`` is for a tool that keeps frames: from its arguments, how many are in memory at once.
    """

    def register(func: Function) -> Function:
        _refuse_twice(name, _tools.get(name), func)
        params = _read_params(func)
        schema = {
            "type": "object",
            "properties": {param.name: param.schema() for param in params},
            "required": [param.name for param in params if param.required],
            "additionalProperties": False,
        }
        _tools[name] = ToolSpec(name, summary, schema, func, cli, mcp, params, holds)
        return func

    return register


def command(name: str, summary: str) -> Callable[[Function], Function]:
    """Make the decorated function a command that is not a tool. It follows the same rules."""

    def register(func: Function) -> Function:
        _refuse_twice(name, _commands.get(name), func)
        _commands[name] = Command(name, summary, func, _read_params(func))
        return func

    return register


def all_tools() -> list[ToolSpec]:
    """Every tool, by name."""
    return [_tools[name] for name in sorted(_tools)]


def all_commands() -> list[Command]:
    """Every command, by name: the ones of tools, and the ones made with :func:`command`."""
    commands = dict(_commands)
    owners: dict[str, str] = {}
    for spec in all_tools():
        if spec.cli is None or spec.cli in _commands:
            continue
        if spec.cli in owners:
            raise ValueError(f"The command '{spec.cli}' belongs to both {owners[spec.cli]} and {spec.name}.")
        owners[spec.cli] = spec.name
        commands[spec.cli] = Command(spec.cli, spec.summary, spec.func, spec.params)
    return [commands[name] for name in sorted(commands)]


def check_limits(spec: ToolSpec, arguments: dict[str, Any]) -> None:
    """Raise if *arguments*, which fit the schema of *spec*, add up to more than one call may ask for."""
    given = {param.name: param.default for param in spec.params if not param.required} | arguments
    width, height = given.get("width"), given.get("height")
    size = re.fullmatch(r"(\d{1,9})x(\d{1,9})", str(given.get("size") or "").lower())
    if size is not None:  # what is no size is refused by the tool
        width, height = int(size[1]), int(size[2])
        if width > LIMITS["width"][1] or height > LIMITS["height"][1]:
            raise _too_much(f"{spec.name}: size: the most is {LIMITS['width'][1]}x{LIMITS['height'][1]}")
    if not width or not height:
        return
    if "duration" in given:
        frames = given.get("fps", 60) * (_LONGEST_DEFAULT if given["duration"] is None else given["duration"])
    else:
        frames = given.get("frames") or 1
    if frames * width * height > MAX_DRAWN:
        raise _too_much(f"{spec.name}: {frames:.0f} frames of {width}x{height} are more than one call may draw")
    held = spec.holds(given) if spec.holds is not None else 0
    if held * width * height > MAX_HELD:
        most = int(MAX_HELD / (width * height))
        raise _too_much(f"{spec.name}: this keeps {held:.0f} frames in memory; at {width}x{height} the most is {most}")


def _too_much(message: str) -> ObliqueError:
    hint = "Ask for a smaller size, a shorter span or fewer frames. The command line has no such limit."
    return ObliqueError("USAGE_ERROR", f"{message}.", hint)


def call(
    func: Callable[..., Result], arguments: dict[str, Any], debug: bool = False, limit: TimeLimit | None = None
) -> Outcome:
    """Run a tool or command function, for as long as *limit* allows.

    Under *debug*, uniform mismatches come back as warnings.
    """
    try:
        inspect.signature(func).bind(**arguments)
    except TypeError as exc:
        raise ObliqueError("USAGE_ERROR", f"{getattr(func, '__name__', 'tool')}: {exc}.") from exc

    def run() -> Result:
        return func(**arguments) if limit is None else limit.run(lambda: func(**arguments))

    if not debug:
        with collect_warnings() as warnings:
            return Outcome(run(), warnings)

    from oblique.core.renderer import set_debug_mode

    set_debug_mode(True)
    try:
        with collect_warnings() as warnings:
            return Outcome(run(), warnings)
    finally:
        set_debug_mode(False)


def command_line(spec: ToolSpec, arguments: dict[str, Any]) -> list[str]:
    """The command line, without ``oblique``, that runs *spec* with *arguments*."""
    if spec.cli is None:
        raise ValueError(f"The tool {spec.name} has no command.")
    positional: list[str] = []
    options: list[str] = []
    for param in spec.params:
        if param.name not in arguments:
            continue
        value = arguments[param.name]
        if param.positional:
            positional += value if isinstance(value, list) else [value]
        elif isinstance(value, bool):
            if value != param.default:
                options.append(param.flag if value or param.default is True else f"--no-{param.flag[2:]}")
        elif isinstance(value, dict):
            options += [text for key, number in value.items() for text in (param.flag, f"{key}={number}")]
        elif value is not None:
            options += [text for item in (value if isinstance(value, list) else [value]) for text in (param.flag, item)]
    return [str(text) for text in (spec.cli, *positional, *options)]


def _refuse_twice(name: str, known: Any, func: Callable[..., Any]) -> None:
    # Registering the same function again, when its file is reloaded, is fine.
    if known is not None and (known.func.__module__, known.func.__name__) != (func.__module__, func.__name__):
        raise ValueError(f"'{name}' is already registered by {known.func.__module__}.")


def _read_params(func: Callable[..., Any]) -> tuple[Param, ...]:
    hints = get_type_hints(func)
    docs = {**SHARED_DOCS, **_arg_docs(func)}
    params = []
    for name, parameter in inspect.signature(func).parameters.items():
        where = f"{func.__module__}.{func.__name__}({name})"
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            raise TypeError(f"{where} must be keyword-only: put * first in the signature.")
        if name in _RESERVED:
            raise TypeError(f"{where} takes the name of an option every command has.")
        if name not in hints:
            raise TypeError(f"{where} needs a type hint.")
        if not docs.get(name):
            raise TypeError(f"{where} needs an entry in the docstring's Args: section.")
        hint, optional = _split_optional(hints[name])
        if not _supported(hint):
            raise TypeError(f"{where} has the unsupported type {hints[name]}.")
        params.append(Param(name, hint, optional, parameter.default, docs[name]))
    return tuple(params)


def _split_optional(hint: Any) -> tuple[Any, bool]:
    if get_origin(hint) not in (Union, types.UnionType):
        return hint, False
    rest = [arg for arg in get_args(hint) if arg is not type(None)]
    return (rest[0], True) if len(rest) == 1 else (hint, False)


def _supported(hint: Any) -> bool:
    if get_origin(hint) is Literal:
        kinds = {type(choice) for choice in get_args(hint)}
        return len(kinds) == 1 and kinds <= {str, int, float}
    return hint in (*_JSON_TYPES, list[str], dict[str, float])


def _arg_docs(func: Callable[..., Any]) -> dict[str, str]:
    """The entries of the ``Args:`` section of a docstring, each on one line."""
    section = re.search(r"^Args:\n(.*?)(?=^\S|\Z)", inspect.getdoc(func) or "", re.MULTILINE | re.DOTALL)
    if section is None:
        return {}
    entries = re.findall(r"^ {4}(\w+)(?: \([^)]*\))?:(.*(?:\n {5,}.*|\n(?=\n* {5}))*)", section[1], re.MULTILINE)
    return {name: " ".join(text.split()) for name, text in entries}
