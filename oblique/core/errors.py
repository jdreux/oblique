"""Errors shared by the CLI and the core engine."""

from __future__ import annotations

from enum import IntEnum
from typing import Any


class ExitCode(IntEnum):
    """Enumerate CLI exit codes for consistent error handling."""

    OK = 0
    USAGE = 2
    MISSING_DEPENDENCY = 10
    DEVICE = 20
    GPU = 30
    IO = 40
    INTERNAL = 50


class ObliqueError(RuntimeError):
    """A failure an author can fix, with a stable *code* and, where known, the file and line."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str = "",
        file: str | None = None,
        line: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.file = file
        self.line = line
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "file": self.file,
            "line": self.line,
            "details": self.details,
        }


class CliError(RuntimeError):
    """Structured error with actionable hint and exit code."""

    def __init__(self, cause: str, hint: str, exit_code: ExitCode) -> None:
        super().__init__(cause)
        self.cause = cause
        self.hint = hint
        self.exit_code = exit_code
