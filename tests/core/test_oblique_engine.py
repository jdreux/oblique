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


def test_render_patch_requires_context():
    patch_mod = load_module("oblique.core.oblique_patch", ROOT / "oblique/core" / "oblique_patch.py")
    engine_mod = load_module("oblique.core.oblique_engine", ROOT / "oblique/core" / "oblique_engine.py")
    patch = patch_mod.ObliquePatch(lambda t: None)
    engine = engine_mod.ObliqueEngine(patch)
    with pytest.raises(RuntimeError):
        engine._render_patch(0.0, patch)


def test_render_patch_opens_one_frame_around_tick_and_display_and_closes_it_after_errors(monkeypatch):
    engine = _create_engine()
    engine.ctx = types.SimpleNamespace(screen=types.SimpleNamespace(size=(4, 4)))
    # Imported here, so that it is the module the engine under test uses.
    from oblique.core import frame

    seen = []
    module = types.SimpleNamespace(render_texture=lambda ctx, w, h, t: seen.append(frame.current_frame()))
    monkeypatch.setattr(engine, "_display_frame", lambda tex, t: seen.append(frame.current_frame()))

    def tick(t):
        seen.append(frame.current_frame())
        if t == 1.0:
            raise ValueError("broken patch")
        return module

    engine.patch.tick_callback = tick
    engine._render_patch(0.5, engine.patch)
    assert seen[0] is seen[1] is seen[2]
    assert (seen[0].index, seen[0].t, seen[0].dt, seen[0].fps, seen[0].mode) == (0, 0.5, 1 / 60, 60.0, "live")

    with pytest.raises(ValueError):
        engine._render_patch(1.0, engine.patch)
    assert frame.frame_serial() is None

    engine._render_patch(1.25, engine.patch)
    assert (seen[-1].index, seen[-1].dt) == (2, 0.25)


def test_display_frame_requires_resources():
    engine = _create_engine()
    with pytest.raises(RuntimeError):
        engine._display_frame(object(), 0.0)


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


def test_render_patch_analyses_up_to_what_has_been_played(monkeypatch):
    engine = _create_engine()
    engine.ctx = types.SimpleNamespace(screen=types.SimpleNamespace(size=(4, 4)))
    from oblique.core import frame

    seen = []
    module = types.SimpleNamespace(render_texture=lambda ctx, w, h, t: seen.append(frame.current_frame().audio_time))
    monkeypatch.setattr(engine, "_display_frame", lambda tex, t: None)
    engine.patch.tick_callback = lambda t: module

    engine._render_patch(0.5, engine.patch)
    engine.audio_output = types.SimpleNamespace(timeline=types.SimpleNamespace(head_time=0.25))
    engine._render_patch(0.6, engine.patch)

    assert seen == [0.5, 0.25]
