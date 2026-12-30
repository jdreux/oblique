"""Errors shared by the CLI and the core engine.

Every failure an author can cause is an :class:`ObliqueError`: a code, a message, what to try,
and where possible the file and line to fix.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from enum import IntEnum
from pathlib import Path
from typing import Any


class ExitCode(IntEnum):
    """Enumerate CLI exit codes for consistent error handling."""

    OK = 0
    CHECK_FAILED = 1
    USAGE = 2
    MISSING_DEPENDENCY = 10
    DEVICE = 20
    GPU = 30
    IO = 40
    INTERNAL = 50
    PATCH = 60


_EXIT_CODES = {
    "CHECK_FAILED": ExitCode.CHECK_FAILED,
    "PATCH_NOT_FOUND": ExitCode.USAGE,
    "MODULE_UNKNOWN": ExitCode.USAGE,
    "AUDIO_SOURCE_INVALID": ExitCode.USAGE,
    "SESSION_NOT_FOUND": ExitCode.USAGE,
    "SESSION_LOST": ExitCode.IO,
    "SESSION_NOT_OWNED": ExitCode.USAGE,
    "LIVE_CONTROL_DISABLED": ExitCode.USAGE,
    "LIVE_START_FAILED": ExitCode.PATCH,
    "METHOD_UNKNOWN": ExitCode.USAGE,
    "METHOD_NOT_AVAILABLE": ExitCode.USAGE,
    "BAD_REQUEST": ExitCode.USAGE,
    "USAGE_ERROR": ExitCode.USAGE,
    "TIME_LIMIT": ExitCode.IO,
    "MEDIA_NOT_FOUND": ExitCode.IO,
    "EXPORT_FAILED": ExitCode.IO,
    "IO_ERROR": ExitCode.IO,
    "AUDIO_DEVICE_NOT_FOUND": ExitCode.DEVICE,
    "GL_CONTEXT_UNAVAILABLE": ExitCode.GPU,
    "FFMPEG_MISSING": ExitCode.MISSING_DEPENDENCY,
    "JUDGE_FAILED": ExitCode.IO,
    "VERDICT_INVALID": ExitCode.USAGE,
    "MISSING_DEPENDENCY": ExitCode.MISSING_DEPENDENCY,
    "INTERNAL": ExitCode.INTERNAL,
}
_EXIT_PREFIXES = {
    "PATCH_": ExitCode.PATCH,
    "SHADER_": ExitCode.PATCH,
    "UNIFORM_": ExitCode.PATCH,
    "PARAM_": ExitCode.USAGE,
    "PRESET_": ExitCode.USAGE,
    "SCENE_": ExitCode.USAGE,
    "TAKE_": ExitCode.USAGE,
    "OPTIONS_": ExitCode.USAGE,
}


def exit_code_for(code: str) -> ExitCode:
    """Return the exit code of the error code *code*; an unknown code is ``INTERNAL``."""
    if code in _EXIT_CODES:
        return _EXIT_CODES[code]
    return next(
        (status for prefix, status in _EXIT_PREFIXES.items() if code.startswith(prefix)),
        ExitCode.INTERNAL,
    )


class ObliqueError(RuntimeError):
    """A failure with a stable code, a hint and, where known, the file and line to fix."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str = "",
        file: str | Path | None = None,
        line: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.file = None if file is None else str(file)
        self.line = line
        self.details = details or {}

    @property
    def exit_code(self) -> ExitCode:
        return exit_code_for(self.code)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "file": self.file,
            "line": self.line,
            "details": self.details,
        }


class CliError(ObliqueError):
    """An error that names its exit code. ``cause`` is the message."""

    _DEFAULT_CODES = {
        ExitCode.USAGE: "USAGE_ERROR",
        ExitCode.MISSING_DEPENDENCY: "MISSING_DEPENDENCY",
        ExitCode.DEVICE: "AUDIO_DEVICE_NOT_FOUND",
        ExitCode.GPU: "GL_CONTEXT_UNAVAILABLE",
        ExitCode.IO: "IO_ERROR",
    }

    def __init__(self, cause: str, hint: str, exit_code: ExitCode, code: str | None = None) -> None:
        super().__init__(code or self._DEFAULT_CODES.get(exit_code, "INTERNAL"), cause, hint)
        self.cause = cause
        self._exit_code = exit_code

    @property
    def exit_code(self) -> ExitCode:
        return self._exit_code


class NotFoundError(ObliqueError, FileNotFoundError):
    """A missing file. Also a :class:`FileNotFoundError`, for callers that catch that."""

    def __str__(self) -> str:
        return self.message


def media_not_found(kind: str, path: str, searched: Sequence[str | Path]) -> NotFoundError:
    """The error for a missing media or audio file, with the path tried and the working directory."""
    cwd = os.getcwd()
    tried = [str(candidate) for candidate in searched]
    return NotFoundError(
        "MEDIA_NOT_FOUND",
        f"{kind} file '{path}' was not found. Checked: {', '.join(tried)}. Working directory: {cwd}.",
        "Fix the path, or give one relative to the working directory.",
        details={"path": path, "searched": tried, "cwd": cwd},
    )


def as_oblique_error(exc: Exception, debug: bool = False) -> ObliqueError:
    """*exc* itself if it already is an :class:`ObliqueError`, else the one that reports it."""
    if isinstance(exc, ObliqueError):
        return exc
    from oblique.inputs.audio.sources import AudioDeviceError

    if isinstance(exc, AudioDeviceError):
        hint = "Run 'oblique list-devices', or render with --audio test:groove."
        return ObliqueError("AUDIO_DEVICE_NOT_FOUND", str(exc), hint)
    hint = "" if debug else "Run again with --debug for the traceback."
    return ObliqueError("INTERNAL", f"{type(exc).__name__}: {exc}", hint)


def format_error(err: ObliqueError, label: str = "error") -> str:
    """Return ``label[CODE]: message``, then ``at file:line`` and ``hint:`` where known."""
    lines = [f"{label}[{err.code}]: {err.message}"]
    if err.file:
        lines.append(f"at {err.file}" + (f":{err.line}" if err.line else ""))
    if err.hint:
        lines.append(f"hint: {err.hint}")
    return "\n".join(lines)


_collectors: list[list[ObliqueError]] = []


@contextmanager
def collect_warnings(isolated: bool = False) -> Iterator[list[ObliqueError]]:
    """Collect the warnings reported inside the block, each distinct one once.

    With *isolated*, blocks around this one do not see them.
    """
    found: list[ObliqueError] = []
    outer = _collectors[:]
    if isolated:
        _collectors.clear()
    _collectors.append(found)
    try:
        yield found
    finally:
        _collectors[:] = outer


def add_warning(diagnostic: ObliqueError) -> None:
    """Hand *diagnostic* to every open :func:`collect_warnings` block."""
    for found in _collectors:
        if all(known.to_dict() != diagnostic.to_dict() for known in found):
            found.append(diagnostic)
