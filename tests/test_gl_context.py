"""Tests for headless context creation and the ``gpu`` fixture helper."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.conftest import create_gpu_context

CHAIN = Path(__file__).parent / "reference_patches/ref_chain.py"


def _fake_moderngl(monkeypatch, working_backend):
    """Replace moderngl in ``oblique.core.gl_context``; only *working_backend* succeeds."""
    from oblique.core import gl_context

    calls: list[dict] = []

    def create_context(**kwargs):
        calls.append(kwargs)
        backend = kwargs.get("backend", "default")
        if backend != working_backend:
            raise Exception(f"{backend} unavailable")
        return backend

    fake = SimpleNamespace(create_context=create_context, __version__="fake")
    monkeypatch.setattr(gl_context, "moderngl", fake)
    return gl_context, calls


@pytest.mark.parametrize(
    "platform, working, expected_calls",
    [
        ("linux", "egl", [{"standalone": True, "backend": "egl"}]),
        ("linux", "default", [{"standalone": True, "backend": "egl"}, {"standalone": True}]),
        ("darwin", "default", [{"standalone": True}]),
    ],
)
def test_backend_order(monkeypatch, platform, working, expected_calls):
    gl_context, calls = _fake_moderngl(monkeypatch, working)
    monkeypatch.setattr(gl_context.sys, "platform", platform)

    assert gl_context.create_headless_context() == working
    assert calls == expected_calls


def test_render_without_gl_exits_30_with_hint(monkeypatch, capsys):
    from oblique import cli

    _fake_moderngl(monkeypatch, working_backend=None)

    assert cli.main(["render", str(CHAIN), "--width", "8", "--height", "8", "--inspect"]) == 30

    err = capsys.readouterr().err
    assert "libegl1 libgl1-mesa-dri" in err
    assert "xvfb-run -a" in err


@pytest.mark.parametrize(
    "require, outcome",
    [("1", pytest.fail.Exception), ("0", pytest.skip.Exception), (None, pytest.skip.Exception)],
)
def test_gpu_fixture_without_gpu(monkeypatch, require, outcome):
    _fake_moderngl(monkeypatch, working_backend=None)
    if require is None:
        monkeypatch.delenv("OBLIQUE_REQUIRE_GPU", raising=False)
    else:
        monkeypatch.setenv("OBLIQUE_REQUIRE_GPU", require)

    with pytest.raises(outcome):
        create_gpu_context()
