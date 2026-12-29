"""Shared pytest fixtures."""

import os

import pytest


def create_gpu_context():
    """Return a real headless context, or fail/skip the current test.

    ``OBLIQUE_REQUIRE_GPU=1`` turns an unavailable GPU into a failure.
    """
    from core import gl_context

    # Some unit tests leave a stub ``moderngl`` behind, which is not a GPU.
    if not hasattr(gl_context.moderngl, "__version__"):
        reason = "moderngl is stubbed"
    else:
        try:
            return gl_context.create_headless_context()
        except RuntimeError as exc:
            reason = str(exc)

    if os.environ.get("OBLIQUE_REQUIRE_GPU") == "1":
        pytest.fail(f"OBLIQUE_REQUIRE_GPU=1 but no GPU context: {reason}")
    pytest.skip(f"No headless GPU context: {reason}")


# Module scope: a context is only current until another one is created.
@pytest.fixture(scope="module")
def gpu():
    """A headless ModernGL context."""
    ctx = create_gpu_context()
    yield ctx
    ctx.release()
