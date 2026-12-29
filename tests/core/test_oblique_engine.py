import sys
import types
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from pathlib import Path

import numpy as np
import pytest

from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.usefixtures("stubbed_deps")


def _create_engine():
    patch_mod = load_module("oblique.core.oblique_patch", ROOT / "oblique/core" / "oblique_patch.py")
    engine_mod = load_module("oblique.core.oblique_engine", ROOT / "oblique/core" / "oblique_engine.py")
    patch = patch_mod.ObliquePatch(lambda t: None)
    return engine_mod.ObliqueEngine(patch, hot_reload_shaders=True)


def test_get_performance_stats():
    engine = _create_engine()
    pm = engine.performance_monitor
    pm.begin_frame()
    pm.end_frame()
    stats = engine.get_performance_stats()
    assert stats is not None
    assert "avg_fps" in stats


def test_a_frame_needs_a_window():
    engine = _create_engine()
    with pytest.raises(RuntimeError):
        engine._show_next_frame()


def _run(engine, monkeypatch, frames):
    """Run the engine for *frames* frames. Returns their results and what went to the window."""
    import glfw

    # Imported here, so that they are the modules the engine under test uses.
    from oblique.core import oblique_engine

    window = []
    monkeypatch.setattr(glfw, "window_should_close", lambda win: False)
    monkeypatch.setattr(glfw, "swap_buffers", lambda win: window.append("swap"))
    monkeypatch.setattr(
        oblique_engine, "render_fullscreen_quad", lambda ctx, shader, uniforms: window.append(uniforms["u_texture"])
    )
    engine.frame_duration = 0.0
    results = []

    def before_frame():
        if len(results) == frames:
            engine.stop()

    engine.run(before_frame, results.append)
    return results, window


def test_run_shows_every_frame_and_survives_a_broken_patch(monkeypatch):
    engine = _create_engine()
    from oblique.core import frame

    seen = []
    module = types.SimpleNamespace(render_texture=lambda ctx, w, h, t: ctx.texture((w, h), 4, "f4", 1))

    def tick(t):
        seen.append(frame.current_frame())
        if len(seen) == 2:
            raise ValueError("broken patch")
        return module

    engine.patch.tick_callback = tick
    results, window = _run(engine, monkeypatch, frames=3)

    assert [(f.index, f.fps, f.mode) for f in seen] == [(i, 60.0, "live") for i in range(3)]
    assert [result.error is not None for result in results] == [False, True, False]
    # The picture goes out each time, also when the patch failed.
    assert window == [item for result in results for item in (result.texture, "swap")]
    assert frame.frame_serial() is None
    assert engine.runner is None and engine.running is False


def test_display_clears_the_window_to_black(monkeypatch):
    engine = _create_engine()
    engine._create_window()
    cleared = []
    monkeypatch.setattr(engine.ctx, "clear", lambda *color: cleared.append(color), raising=False)
    engine._display(engine.runner.present)
    assert cleared == [(0.0, 0.0, 0.0, 1.0)]


def test_the_window_size_is_the_render_size(monkeypatch):
    engine = _create_engine()
    sizes = []

    def render_texture(ctx, w, h, t):
        sizes.append((w, h))
        return ctx.texture((w, h), 4, "f4", 1)

    engine.patch.tick_callback = lambda t: types.SimpleNamespace(render_texture=render_texture)
    engine._create_window()
    engine._show_next_frame()
    import glfw

    monkeypatch.setattr(glfw, "get_window_size", lambda window: (6, 4))  # the window is resized
    engine._show_next_frame()
    assert sizes == [(1, 1), (6, 4)]
    assert engine.runner.present.size == (6, 4)


def test_audio_stream_playback(monkeypatch):
    patch_mod = load_module("oblique.core.oblique_patch", ROOT / "oblique/core" / "oblique_patch.py")
    engine_mod = load_module("oblique.core.oblique_engine", ROOT / "oblique/core" / "oblique_engine.py")
    import sounddevice as sd

    writes = []

    class DummyOutputStream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def write(self, chunk):
            writes.append(chunk)

    monkeypatch.setattr(sd, "OutputStream", DummyOutputStream)

    class DummyInput:
        sample_rate = 48000
        num_channels = 1
        chunk_size = 1
        device_name = "dummy"

        def __init__(self):
            self.calls = 0

        def read(self):
            if self.calls == 0:
                self.calls += 1
                return np.ones((1, 1), dtype=np.float32)
            return np.zeros((0, 1), dtype=np.float32)

    patch = patch_mod.ObliquePatch(lambda t: None)
    engine = engine_mod.ObliqueEngine(patch)
    engine.running = True
    engine._audio_stream_playback(DummyInput())
    assert len(writes) == 1


def test_list_monitors():
    import glfw

    engine_mod = load_module("oblique.core.oblique_engine", ROOT / "oblique/core" / "oblique_engine.py")

    monitors = [object()]
    glfw.get_monitors = lambda: monitors
    glfw.get_monitor_name = lambda m: "Test"
    video_mode = types.SimpleNamespace(size=(800, 600), refresh_rate=60)
    glfw.get_video_mode = lambda m: video_mode

    engine_mod.ObliqueEngine.list_monitors()


def test_audio_playback_moves_the_head_after_writing(monkeypatch):
    engine = _create_engine()
    import sounddevice as sd

    events = []

    class RecordingStream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def write(self, chunk):
            events.append("write")

    monkeypatch.setattr(sd, "OutputStream", RecordingStream)

    class TimedInput:
        sample_rate = 48000
        num_channels = 1
        chunk_size = 1
        device_name = "timed"
        chunks = [np.ones((1, 1), dtype=np.float32), np.zeros((0, 1), dtype=np.float32)]

        def read(self):
            raise AssertionError("playback must use next_chunk")

        def next_chunk(self):
            return self.chunks.pop(0)

        def played(self, chunk):
            events.append("played")

    engine.running = True
    engine._audio_stream_playback(TimedInput())
    assert events == ["write", "played"]


def test_frames_hear_up_to_what_has_been_played():
    engine = _create_engine()
    engine.audio_output = types.SimpleNamespace(timeline=types.SimpleNamespace(head_time=0.25))
    engine._create_window()
    engine.audio_output.timeline.head_time = 0.5
    assert engine._show_next_frame().frame.audio_time == 0.5
