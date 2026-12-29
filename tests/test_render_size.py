"""The size that ``oblique start`` and ``live`` draw at."""

from __future__ import annotations

import sys
from argparse import Namespace

import glfw
import pytest

from oblique import cli, launch, live
from oblique.core import oblique_engine, patch_loader


@pytest.fixture
def retina(monkeypatch) -> list:
    """A stub for a 1920x1080 window on a screen with two framebuffer pixels per window pixel."""
    calls: list = []
    for name, value in {
        "init": lambda: True,
        "window_hint": lambda *a: None,
        "create_window": lambda *a: "window",
        "destroy_window": calls.append,
        "get_window_size": lambda window: (1920, 1080),
        "get_framebuffer_size": lambda window: (3840, 2160),
    }.items():
        monkeypatch.setattr(glfw, name, value)
    return calls


@pytest.mark.parametrize(
    ("density", "scale", "expected"),
    [(1, 1.0, (1920, 1080)), (2, 1.0, (3840, 2160)), ("auto", 1.0, (3840, 2160)), (1, 0.25, (480, 270))],
)
def test_render_size(retina, density, scale, expected) -> None:
    assert oblique_engine.startup_render_size(1920, 1080, None, density, scale) == expected
    assert retina == ["window"]  # the window that was asked is closed again


def test_render_size_is_at_least_one_pixel(monkeypatch) -> None:
    monkeypatch.setattr(glfw, "get_window_size", lambda window: (0, 0))
    assert oblique_engine.render_size("minimised", 1, 1.0) == (1, 1)


@pytest.mark.parametrize(("flags", "expected"), [([], (1920, 1080)), (["--pixel-density", "auto"], (3840, 2160))])
def test_start_builds_the_patch_at_the_render_size(retina, monkeypatch, flags, expected) -> None:
    built: list = []
    patch = Namespace(patch=None)
    monkeypatch.setattr(patch_loader, "load_patch", lambda ref, *size: built.append(size) or patch)
    monkeypatch.setattr(oblique_engine, "ObliqueEngine", lambda **options: Namespace(run=lambda *hooks: None))
    monkeypatch.setattr(launch, "configure_logging", lambda *args, **options: None)

    assert cli.main(["start", "some.patch", "--width", "1920", "--height", "1080", *flags]) == 0
    assert built == [expected]


@pytest.mark.parametrize("command", ["start", "live"])
def test_dry_run_shows_the_flags(command, capsys) -> None:
    patch = "projects.demo.demo_audio_file"
    assert cli.main([command, patch, "--pixel-density", "auto", "--render-scale", "0.5", "--dry-run"]) == 0
    assert "Pixel density: auto, render scale: 0.5" in capsys.readouterr().out


def test_live_passes_the_flags_on(monkeypatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr(live, "main", lambda: seen.append(sys.argv))

    patch = "projects.demo.demo_audio_file"
    assert cli.main(["live", patch, "--pixel-density", "2", "--render-scale", "0.25"]) == 0

    assert seen[0][seen[0].index("--pixel-density") + 1] == "2"
    assert seen[0][seen[0].index("--render-scale") + 1] == "0.25"


@pytest.mark.parametrize("flags", [["--pixel-density", "3"], ["--render-scale", "0.1"], ["--render-scale", "1.5"]])
def test_values_out_of_range_are_refused(flags) -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["live", *flags])
