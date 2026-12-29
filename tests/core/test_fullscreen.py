"""Fullscreen output, with a fake window library: two displays, one of which gets unplugged."""

import ctypes
import os
import sys
import types

import pytest

from oblique import cli
from tests.core.test_oblique_engine import ROOT, _create_engine, _run
from tests.utils.stubs import load_module

_PATCH = "projects.demo.demo_audio_file"


class _Handle(ctypes.Structure):
    _fields_ = [("number", ctypes.c_int)]


class Displays:
    """The parts of GLFW that fullscreen uses, recording what is asked of them."""

    def __init__(self, monkeypatch) -> None:
        import glfw

        self.handles = [_Handle(0), _Handle(1)]
        self.names = [b"Built-in", b"EPSON PJ"]
        self.modes = [
            types.SimpleNamespace(size=(1512, 982), bits=(8, 8, 8), refresh_rate=120),
            types.SimpleNamespace(size=(1920, 1080), bits=(8, 8, 8), refresh_rate=50),
        ]
        self.hints: dict = {}
        self.created: list = []
        self.cursor: list = []
        self.moves: list = []
        self.callback = None
        self.filled = None
        self.pending: list = []  # monitor events for the next poll
        self.framebuffer = (3840, 2160)
        self.window_size = (1920, 1080)
        for name, hint in (
            ("AUTO_ICONIFY", "iconify"),
            ("RED_BITS", "red"),
            ("GREEN_BITS", "green"),
            ("BLUE_BITS", "blue"),
            ("REFRESH_RATE", "refresh"),
            ("CURSOR", "cursor"),
            ("CURSOR_HIDDEN", "hidden"),
            ("CURSOR_NORMAL", "normal"),
            ("DISCONNECTED", "disconnected"),
        ):
            monkeypatch.setattr(glfw, name, hint, raising=False)
        for name, function in {
            "window_hint": self.hints.__setitem__,
            "create_window": self.create_window,
            "get_monitors": lambda: [ctypes.pointer(handle) for handle in self.handles],
            "get_primary_monitor": lambda: ctypes.pointer(self.handles[0]),
            "get_monitor_name": lambda m: self.names[m.contents.number],
            "get_video_mode": lambda m: self.modes[m.contents.number],
            "get_monitor_pos": lambda m: (1512 * m.contents.number, 0),
            "get_monitor_workarea": lambda m: (0, 0, *self.modes[m.contents.number].size),
            "get_window_monitor": lambda window: self.filled,
            "set_monitor_callback": self.set_monitor_callback,
            "set_input_mode": lambda window, mode, value: self.cursor.append(value),
            "set_window_monitor": lambda window, *args: self.moves.append(args),
            "get_window_size": lambda window: self.window_size,
            "get_framebuffer_size": lambda window: self.framebuffer,
            "poll_events": self.poll_events,
        }.items():
            monkeypatch.setattr(glfw, name, function, raising=False)

    def create_window(self, width, height, title, monitor, share):
        self.created.append((width, height, None if monitor is None else monitor.contents.number))
        self.filled = monitor
        return object()

    def set_monitor_callback(self, callback) -> None:
        self.callback = callback

    def poll_events(self) -> None:
        while self.pending:
            number = self.pending.pop(0)
            handle = ctypes.pointer(self.handles[number])  # a new handle, as GLFW's callback gives
            self.callback(handle, "disconnected")


@pytest.fixture
def displays(stubbed_deps, monkeypatch) -> Displays:
    return Displays(monkeypatch)


def _fullscreen_engine(monitor):
    engine = _create_engine()
    engine.monitor, engine.fullscreen = monitor, True
    return engine


@pytest.mark.parametrize(
    ("wanted", "size", "index", "rate"), [("epson", (1920, 1080), 1, 50), (None, (1512, 982), 0, 120)]
)
def test_fullscreen_covers_the_monitor_at_its_video_mode(displays, wanted, size, index, rate) -> None:
    engine = _fullscreen_engine(wanted)
    engine._create_window()
    assert displays.created == [(*size, index)]
    assert displays.hints["refresh"] == rate and displays.hints["iconify"] is False
    assert displays.cursor == ["hidden"]
    assert engine.runner.intervals.period == pytest.approx(1 / min(rate, 60))


def test_a_window_keeps_its_cursor_and_is_centred(displays, monkeypatch) -> None:
    import glfw

    positions = []
    monkeypatch.setattr(glfw, "set_window_pos", lambda window, x, y: positions.append((x, y)))
    engine = _create_engine()
    engine.monitor = "epson"
    engine._create_window()
    assert displays.created == [(800, 600, None)] and positions == [(1512 + 560, 240)]
    assert displays.cursor == [] and displays.callback is None


def test_the_viewport_is_the_framebuffer(displays) -> None:
    engine = _fullscreen_engine(1)
    engine._create_window()
    engine._show_next_frame()
    assert engine.ctx.viewport == (0, 0, 3840, 2160)
    assert engine.runner.present.size == (1920, 1080)  # --pixel-density 1


def test_losing_the_monitor_falls_back_to_a_window(displays, monkeypatch) -> None:
    engine = _fullscreen_engine("epson")
    events: list[dict] = []
    engine.on_status = events.append
    displays.pending = [1]
    module = types.SimpleNamespace(render_texture=lambda ctx, w, h, t: ctx.texture((w, h), 4, "f4", 1))
    engine.patch.tick_callback = lambda t: module
    results, _ = _run(engine, monkeypatch, frames=3)

    assert len(results) == 3 and all(result.error is None for result in results)  # it did not exit
    assert events == [{"display": "lost", "monitor": "EPSON PJ", "fullscreen": False}]
    assert displays.moves == [(None, 356, 191, 800, 600, 0)]  # centred on the primary display
    assert displays.cursor == ["hidden", "normal"]
    assert engine.fullscreen is False and engine.monitor is None
    assert displays.callback is None  # unregistered on the way out


def test_losing_another_monitor_changes_nothing(displays, monkeypatch) -> None:
    engine = _fullscreen_engine("epson")
    events: list[dict] = []
    engine.on_status = events.append
    displays.pending = [0]
    _run(engine, monkeypatch, frames=2)
    assert events == [] and displays.moves == []


def test_a_failing_status_listener_does_not_stop_the_show(displays, monkeypatch) -> None:
    engine = _fullscreen_engine(1)
    engine.on_status = lambda status: 1 / 0
    displays.pending = [1]
    results, _ = _run(engine, monkeypatch, frames=3)
    assert len(results) == 3 and displays.moves


@pytest.mark.parametrize(
    ("density", "scale", "expected"), [(1, 1.0, (1920, 1080)), ("auto", 1.0, (3840, 2160)), (1, 0.5, (960, 540))]
)
def test_the_patch_is_built_at_the_fullscreen_size(displays, monkeypatch, density, scale, expected) -> None:
    engine_mod = load_module("oblique.core.oblique_engine", ROOT / "oblique/core" / "oblique_engine.py")
    displays.framebuffer, displays.window_size = (1600, 1200), (800, 600)  # the hidden window, Retina
    assert engine_mod.startup_render_size(800, 600, "epson", density, scale, fullscreen=True) == expected
    assert displays.created == [(800, 600, None)]  # asked through a window that does not fill the screen


@pytest.mark.parametrize(("platform", "started"), [("darwin", True), ("linux", False)])
def test_the_display_is_kept_awake_on_macos(displays, monkeypatch, platform, started) -> None:
    engine = _create_engine()
    calls: list = []

    class Caffeinate:
        def __init__(self, command, **options) -> None:
            calls.append(command)

        def terminate(self) -> None:
            calls.append("terminate")

        def wait(self) -> None:
            calls.append("wait")

    engine_module = sys.modules[type(engine).__module__]
    monkeypatch.setattr(engine_module.sys, "platform", platform)
    monkeypatch.setattr(engine_module.subprocess, "Popen", Caffeinate)
    _run(engine, monkeypatch, frames=1)
    pid = str(os.getpid())
    assert calls == ([["caffeinate", "-d", "-w", pid], "terminate", "wait"] if started else [])


@pytest.mark.parametrize("command", ["start", "live"])
def test_the_flags(command, capsys) -> None:
    assert cli.main([command, _PATCH, "--fullscreen", "--monitor", "hdmi", "--dry-run"]) == 0
    assert "Fullscreen: monitor hdmi" in capsys.readouterr().out
    assert cli.build_parser().parse_args([command, _PATCH, "--monitor", "1"]).monitor == 1


def test_live_passes_fullscreen_on(monkeypatch) -> None:
    from oblique import live

    seen: list[list[str]] = []
    monkeypatch.setattr(live, "main", lambda: seen.append(sys.argv))
    assert cli.main(["live", _PATCH, "--fullscreen", "--monitor", "EPSON PJ"]) == 0
    assert "--fullscreen" in seen[0] and seen[0][seen[0].index("--monitor") + 1] == "EPSON PJ"
