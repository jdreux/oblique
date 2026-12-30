"""``oblique mcp``: the toolkit as a Model Context Protocol server on standard input and output.

One MCP tool per entry of the table in :mod:`oblique.toolkit.registry`. A call checks its arguments,
runs the tool's function and wraps the result; there is no other logic here. Standard output belongs
to the protocol, and everything else goes to standard error.

The ``mcp`` package is an optional extra, so it is only imported inside :func:`serve` and
:func:`build_server`.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import io
import json
import math
import os
import sys
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError, as_oblique_error
from oblique.core.git_revision import PREFIX, spelled_file
from oblique.core.logger import configure_logging
from oblique.core.patch_loader import parse_patch_reference
from oblique.core.paths import bundled_doc
from oblique.core.sketchbook import patch_path
from oblique.toolkit import all_tools, session
from oblique.toolkit.registry import ToolSpec, call, check_limits
from oblique.toolkit.results import image_paths, to_json
from oblique.toolkit.running import allow_control
from oblique.toolkit.sketchbook import parse_option
from oblique.toolkit.time_limit import TimeLimit

if TYPE_CHECKING:
    from mcp.server import MCPServer
    from mcp.types import CallToolResult, ImageContent

# Arguments by name that name a patch or a file, wherever a tool has them.
_PATCH_ARGUMENTS = ("patch", "a", "b")
_PATH_ARGUMENTS = ("out_dir", "output", "params", "dest", "compare", "record")
_WRITE_BESIDE_PATCH = ("note", "take_save", "take_restore")  # tools
_OPTIONS_ARGUMENT = "options"  # of variations: some name a patch
_AUDIO_ARGUMENT = "audio"

MAX_EDGE = 1568  # longest side of an image that is sent
MAX_PNG_BYTES = 1_000_000  # a larger PNG is sent as JPEG
JPEG_QUALITY = 85
_LINE = 300  # longest text line of a result
TIME_LIMIT = 600.0  # seconds that one call may take
_GRACE_SECONDS = 20.0  # for a call that was interrupted to clean up

_RESOURCES = {
    "oblique://guide": ("guide", "agent-guide.md", "text/markdown", "How to build a patch with these tools."),
    "oblique://building-together": (
        "building-together",
        "building-together.md",
        "text/markdown",
        "How an artist and an agent build a patch round by round. Read it before you change a patch with someone.",
    ),
    "oblique://catalog": ("catalog", "catalog/catalog.json", "application/json", "Every module and its values."),
}

_INSTRUCTIONS = """\
Oblique draws patches, Python files that turn music into pictures. The artist directs, and you do the work and \
show it. Read oblique://building-together before you build with someone, and oblique://guide for how patches work. \
Start with live_sessions and sketchbook: they say what is on the artist's screen and what was already decided."""

_BUILD_TOGETHER = """\
Build the Oblique patch {patch} together with me. I direct: you bring ideas, do the work and show me.{idea}

Read the resource oblique://building-together first and follow it. Then call sketchbook for this patch, if it \
exists, and live_sessions, and tell me in two or three lines where we are. If no direction is noted yet, ask me \
for it before you change anything."""


def refuse_outside(arguments: dict[str, Any], root: Path) -> None:
    """Raise if an argument names a file or folder that is not inside *root*, the working directory.

    Module references such as ``package.module`` are names that Python looks up, not paths.
    """
    spelled = []
    paths = [arguments[name] for name in _PATH_ARGUMENTS if arguments.get(name)]
    references = [arguments.get(name) for name in _PATCH_ARGUMENTS]
    references += [parse_option(option, "")[1] for option in arguments.get(_OPTIONS_ARGUMENT) or ()]
    for reference in references:
        if not reference:
            continue
        of_revision = reference.startswith(PREFIX)
        if reference.startswith((PREFIX, "take:")):
            reference = reference.split(":", 2)[-1]
        parsed = parse_patch_reference(reference)
        if of_revision and parsed.kind == "file":  # loaded by its spelling, whatever is there now
            spelled.append(spelled_file(reference))
        if parsed.kind == "file":
            paths.append(parsed.source)
    audio = arguments.get(_AUDIO_ARGUMENT)
    if audio and audio != "patch" and not audio.startswith(("test:", "device:")):
        paths.append(audio)

    root = root.resolve()
    # expanduser too, as some tools expand "~" and some do not.
    places = [(path, Path(spelling).resolve()) for path in paths for spelling in {path, os.path.expanduser(path)}]
    for path, place in [*places, *((path, path) for path in spelled)]:
        if not place.is_relative_to(root):
            raise ObliqueError(
                "USAGE_ERROR",
                f"'{path}' is outside the working directory '{root}'.",
                "Use a path inside it, or start 'oblique mcp --workdir' at a folder that holds it.",
            )


def read_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> dict[str, Any]:
    """*arguments* checked against the tool's schema, with numbers as the types the command line gives."""
    from jsonschema import Draft202012Validator

    errors = sorted(Draft202012Validator(spec.params_schema).iter_errors(arguments), key=lambda error: str(error.path))
    if errors:
        where = ".".join(str(part) for part in errors[0].path)
        message = f"{spec.name}: {where + ': ' if where else ''}{errors[0].message}"
        raise ObliqueError("USAGE_ERROR", message, "See the tool's input schema.")
    for name, value in arguments.items():  # NaN is neither below nor above a limit
        numbers = value.values() if isinstance(value, dict) else (value,)
        if any(isinstance(number, float) and not math.isfinite(number) for number in numbers):
            raise ObliqueError("USAGE_ERROR", f"{spec.name}: {name}: not a finite number.")
    check_limits(spec, arguments)
    read = dict(arguments)
    for param in spec.params:
        value = read.get(param.name)
        if value is None:
            continue
        if param.hint in (int, float):
            read[param.name] = param.hint(value)
        elif param.hint == dict[str, float]:
            read[param.name] = {key: float(number) for key, number in value.items()}
    return read


def encode_image(path: str) -> ImageContent:
    """The image at *path* as a PNG of at most ``MAX_EDGE`` on its long side, or as a JPEG if that is large."""
    from mcp.server.mcpserver import Image
    from PIL import Image as Pictures

    with Pictures.open(path) as opened:
        picture = opened.convert("RGBA" if opened.has_transparency_data else "RGB")
    picture.thumbnail((MAX_EDGE, MAX_EDGE), Pictures.Resampling.LANCZOS)  # only ever makes it smaller
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    kind = "png"
    if buffer.tell() > MAX_PNG_BYTES:
        buffer = io.BytesIO()
        picture.convert("RGB").save(buffer, format="JPEG", quality=JPEG_QUALITY)
        kind = "jpeg"
    return Image(data=buffer.getvalue(), format=kind).to_image_content()


def _one_line(text: str) -> str:
    line = "; ".join(part.strip() for part in text.splitlines() if part.strip())
    return line if len(line) <= _LINE else f"{line[: _LINE - 3]}..."


def _failed(err: ObliqueError) -> CallToolResult:
    from mcp.types import CallToolResult, TextContent

    text = f"{err.code}: {err.message.rstrip('.')}. {err.hint}".rstrip()
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=json.loads(json.dumps(to_json(err.to_dict()), default=str)),
        is_error=True,
    )


class Worker:
    """The one thread that runs tools, one call at a time, and holds the toolkit session."""

    def __init__(self, time_limit: float = TIME_LIMIT, grace: float = _GRACE_SECONDS) -> None:
        self.time_limit = time_limit
        self._grace = grace  # seconds that an interrupted call has to come back
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="oblique-tools")
        self._last: Future | None = None
        self._turn = asyncio.Lock()

    @property
    def busy(self) -> bool:
        return self._last is not None and not self._last.done()

    def do(self, work: Callable[..., Any], *arguments: Any) -> Any:
        """Run *work* on the thread, and wait for it."""
        return self._pool.submit(work, *arguments).result()

    def idle(self) -> bool:
        """Wait a while for the last call, which was interrupted when the client left, and say whether it is over."""
        if self._last is not None:
            wait([self._last], timeout=self._grace)
        return not self.busy

    async def run(self, work: Callable[[TimeLimit], CallToolResult]) -> CallToolResult:
        """What *work* returns. A call that does not end when interrupted is given up, and so are those after it.

        When the client takes a call back, it is interrupted too.
        """
        async with self._turn:
            if self.busy:
                await asyncio.wait([asyncio.wrap_future(self._last)], timeout=self._grace)
            if self.busy:
                return _failed(_stuck("An earlier call is still running and cannot be ended"))
            limit = TimeLimit(self.time_limit)
            self._last = self._pool.submit(work, limit)
            try:
                await asyncio.wait([asyncio.wrap_future(self._last)], timeout=self.time_limit + self._grace)
            except asyncio.CancelledError:
                limit.interrupt()
                raise
            if self.busy:
                return _failed(_stuck(f"The call is still running after {self.time_limit:g} s and cannot be ended"))
            return self._last.result()


def _stuck(message: str) -> ObliqueError:
    hint = "Restart this MCP server. Look in the patch for a sleep, or a shader that takes very long."
    return ObliqueError("TIME_LIMIT", f"{message}.", hint)


def run_tool(spec: ToolSpec, arguments: dict[str, Any], root: Path, limit: TimeLimit | None = None) -> CallToolResult:
    """Run one call. Every failure comes back as a result with ``is_error``, never as an exception."""
    from mcp.types import CallToolResult, TextContent

    try:
        # Standard output carries the protocol; patches and tools may print.
        with contextlib.redirect_stdout(sys.stderr):
            importlib.invalidate_caches()  # so that files written since the last call are found
            arguments = read_arguments(spec, arguments)
            refuse_outside(arguments, root)
            if spec.name in _WRITE_BESIDE_PATCH:  # so a module's name is not enough here
                refuse_outside({"patch": str(patch_path(arguments["patch"]))}, root)
            outcome = call(spec.func, arguments, limit=limit)
            result = outcome.result
            images = [encode_image(path) for path in image_paths(result)]
            text = _one_line(result.summary())
            if outcome.warnings:
                text = _one_line(f"{text} (warnings: {'; '.join(f'{w.code}: {w.message}' for w in outcome.warnings)})")
        return CallToolResult(
            content=[TextContent(type="text", text=text), *images], structured_content=result.to_dict()
        )
    except (Exception, SystemExit) as exc:  # a patch may call sys.exit
        if isinstance(exc, SystemExit):
            exc = ObliqueError("PATCH_TICK_FAILED", f"The patch called sys.exit({exc.code!r}).", "Remove the call.")
        err = as_oblique_error(exc)
        if err.code == "INTERNAL":
            traceback.print_exc(file=sys.stderr)
        return _failed(err)


def _describe(spec: ToolSpec) -> str:
    arguments = [f"- {param.name}: {param.doc}" for param in spec.params]
    return "\n".join([spec.summary, *(["", "Arguments:", *arguments] if arguments else [])])


def _read_document(root: Path, relative: str) -> str:
    """A file of the working directory's docs, or else of Oblique's own."""
    path = root / "docs" / relative
    if path.is_file() and path.resolve().is_relative_to(root):
        return path.read_text(encoding="utf-8")
    path = bundled_doc(relative)
    if path.is_file():
        return path.read_text(encoding="utf-8")
    from mcp.server.mcpserver.exceptions import ResourceError

    raise ResourceError(f"docs/{relative} does not exist in the working directory or in Oblique's own docs.")


def build_server(root: Path, worker: Worker) -> MCPServer:
    """The server. Tools run one at a time on *worker*."""
    from mcp.server import MCPServer
    from mcp.types import CallToolResult, TextContent, Tool

    specs = {spec.name: spec for spec in all_tools() if spec.mcp}

    class ObliqueServer(MCPServer):
        # The SDK derives schemas from signatures; these two methods serve the registry's instead.
        async def list_tools(self) -> list[Tool]:
            return [
                Tool(name=spec.name, description=_describe(spec), input_schema=spec.params_schema)
                for spec in specs.values()
            ]

        async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> CallToolResult:
            spec = specs.get(name)
            if spec is None:
                text = f"USAGE_ERROR: Unknown tool '{name}'."
                return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)
            return await worker.run(lambda limit: run_tool(spec, arguments, root, limit))

    server = ObliqueServer("oblique", log_level="WARNING", instructions=_INSTRUCTIONS)

    @server.prompt(name="build_together", description="Build a patch round by round, with you directing.")
    def build_together(patch: str, idea: str = "") -> str:
        return _BUILD_TOGETHER.format(patch=patch, idea=f"\n\nWhat I have in mind: {idea}" if idea.strip() else "")

    for uri, (name, relative, mime_type, description) in _RESOURCES.items():
        read = _reader(root, relative)
        server.resource(uri, name=name, mime_type=mime_type, description=description)(read)
    return server


def _reader(root: Path, relative: str) -> Any:
    """A resource function. It takes no parameters, which would make the URI a template."""

    def read() -> str:
        return _read_document(root, relative)

    return read


def serve(
    workdir: str = ".",
    log_level: str = "WARNING",
    allow_live_control: bool = False,
    time_limit: float = TIME_LIMIT,
) -> None:
    """Serve MCP on standard input and output until the client closes it, with *workdir* as the root.

    With *allow_live_control* the tools may change running shows, and start and stop their own. A call
    is ended after *time_limit* seconds.
    """
    try:
        from mcp.server import MCPServer  # noqa: F401
    except ImportError as exc:
        raise ObliqueError(
            "MISSING_DEPENDENCY",
            f"'oblique mcp' needs the mcp package, version 2.4 or later: {exc}",
            "Install it with: pip install 'oblique[mcp]' (from a source checkout: pip install -e '.[mcp]')",
        ) from exc

    if not 0 < time_limit <= threading.TIMEOUT_MAX:
        raise ObliqueError("USAGE_ERROR", f"The time limit must be a number of seconds above 0, not {time_limit:g}.")
    root = Path(workdir).expanduser().resolve()
    if not root.is_dir():
        raise ObliqueError("USAGE_ERROR", f"The working directory '{workdir}' is not a folder.")
    os.chdir(root)
    sys.dont_write_bytecode = True  # an edit within the same second must not meet bytecode of the old text
    allow_control(allow_live_control)
    with contextlib.redirect_stdout(sys.stderr):  # the log handler keeps the stream it is given
        configure_logging(level=log_level, log_to_file=False)

    worker = Worker(time_limit)
    shared = session()  # entered and left on the worker: a GL context belongs to one thread
    worker.do(shared.__enter__)
    try:
        build_server(root, worker).run("stdio")
    finally:
        if not worker.idle():  # a call that cannot be ended, and Python would wait for its thread
            sys.stderr.flush()
            os._exit(1)
        worker.do(shared.__exit__, None, None, None)
