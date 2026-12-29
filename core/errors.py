"""Errors shared by the CLI and the core engine."""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """Enumerate CLI exit codes for consistent error handling."""

    OK = 0
    USAGE = 2
    MISSING_DEPENDENCY = 10
    DEVICE = 20
    GPU = 30
    IO = 40
    INTERNAL = 50


class CliError(RuntimeError):
    """Structured error with actionable hint and exit code."""

    def __init__(self, cause: str, hint: str, exit_code: ExitCode) -> None:
        super().__init__(cause)
        self.cause = cause
        self.hint = hint
        self.exit_code = exit_code
