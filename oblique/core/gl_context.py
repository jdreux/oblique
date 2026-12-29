"""Creation of standalone (off-screen) ModernGL contexts."""

from __future__ import annotations

import sys

import moderngl

from oblique.core.errors import CliError, ExitCode

_HINT = "Install libegl1 libgl1-mesa-dri, or run under 'xvfb-run -a'."


def create_headless_context() -> moderngl.Context:
    """Return a standalone GL context that needs no window.

    On Linux the EGL backend is tried first, as it works without an X display,
    then the default backend. Other platforms use the default backend.

    Raises
    ------
    CliError
        With exit code ``GPU`` if no backend can create a context.
    """
    attempts: list[dict[str, str]] = [{}]
    if sys.platform.startswith("linux"):
        attempts.insert(0, {"backend": "egl"})

    failures: list[str] = []
    for options in attempts:
        try:
            return moderngl.create_context(standalone=True, **options)
        except Exception as exc:
            failures.append(f"{options.get('backend', 'default')}: {exc}")

    raise CliError(
        cause=f"Could not create a headless OpenGL context ({'; '.join(failures)}).",
        hint=_HINT,
        exit_code=ExitCode.GPU,
        code="GL_CONTEXT_UNAVAILABLE",
    )
