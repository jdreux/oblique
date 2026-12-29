"""The frame runner and its clocks, on a real GL context."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core import frame, renderer, runner
from oblique.core.errors import ObliqueError
from oblique.core.runner import FrameRunner, LiveClock, OfflineClock
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.testing import golden

ROOT = Path(__file__).resolve().parents[2]
SIZE = (8, 4)

FLAT = """#version 330 core
uniform float u_value;
out vec4 color;
void main() { color = vec4(vec3(u_value), 1.0); }
"""


class FlatModule(BaseAVModule[BaseAVParams, dict]):
    """Every pixel holds the patch time."""

    frag_shader_path = ""  # set per instance

    def __init__(self, shader: Path) -> None:
        self.frag_shader_path = str(shader)
        super().__init__(BaseAVParams(*SIZE))

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_value": t}


@pytest.fixture
def flat(tmp_path) -> FlatModule:
    shader = tmp_path / "flat.frag"
    shader.write_text(FLAT)
    return FlatModule(shader)


@pytest.fixture
def errors(monkeypatch) -> list[str]:
    logged: list[str] = []
    monkeypatch.setattr(runner, "error", logged.append)
    return logged


@pytest.fixture
def make(gpu) -> Iterator[Callable[..., FrameRunner]]:
    """Builds runners whose frame ``i`` is at ``t = i``, live unless told otherwise."""
    renderer.set_ctx(gpu)
    made = []

    def build(tick: Callable, clock=None, size=SIZE, **options) -> FrameRunner:
        patch = ObliquePatch(tick_callback=tick)
        made.append(FrameRunner(patch, clock or OfflineClock(0.0, 1.0), ctx=gpu, size=size, **options))
        return made[-1]

    yield build
    for each in made:
        each.release()
    renderer.cleanup_shader_cache()
    renderer.cleanup_last_good_cache()
    renderer.cleanup_texture_cache()


def value(texture) -> float:
    """The one value that every pixel's red, green and blue hold."""
    pixels = np.frombuffer(texture.read(), dtype=np.float32).reshape(-1, 4)[:, :3]
    assert pixels.min() == pixels.max()
    return float(pixels[0, 0])


# -- clocks --------------------------------------------------------------------


def test_offline_clock_steps_by_the_frame_rate() -> None:
    clock = OfflineClock(2.0, 4)
    assert [clock.next() for _ in range(3)] == [(2.0, 0.25), (2.25, 0.25), (2.5, 0.25)]
    clock.seek(1.0, dt=0.0)
    assert [clock.next() for _ in range(2)] == [(1.0, 0.0), (1.25, 0.25)]


def test_live_clock_measures_from_the_first_frame() -> None:
    times = iter([100.0, 100.5, 102.0])
    clock = LiveClock(fps=50, now=lambda: next(times))
    assert [clock.next() for _ in range(3)] == [(0.0, 0.02), (0.5, 0.1), (2.0, 0.1)]  # dt is clamped


# -- one step ------------------------------------------------------------------


def test_step_opens_one_frame_around_tick_and_render_and_shows_the_result(make, flat) -> None:
    seen = []

    def tick(t: float) -> BaseAVModule:
        seen.append(frame.current_frame())
        return flat

    run = make(tick, OfflineClock(3.0, 2), seed=9)
    results = [run.step(), run.step()]

    assert seen == [result.frame for result in results]
    assert seen[1] == frame.FrameContext(1, 3.5, 0.5, 2.0, 3.5, 9, "live")
    assert frame.frame_serial() is None
    assert results[1].texture is run.present and value(run.present) == 3.5
    stats = results[1].stats
    assert results[1].error is None and 0 < stats.tick_ms + stats.render_ms <= stats.frame_ms

    run.restart(OfflineClock(7.0, 2))
    assert (run.step().frame.index, value(run.present)) == (0, 7.0)


def test_a_device_is_heard_up_to_its_head_and_offline_audio_is_advanced(make, flat) -> None:
    calls = []
    source = SimpleNamespace(is_live=True, timeline=SimpleNamespace(head_time=0.25), advance_to=calls.append)

    assert make(lambda t: flat, source=source).step().frame.audio_time == 0.25
    assert calls == []

    offline = make(lambda t: flat, OfflineClock(5.0, 1), source=source, mode="offline")
    assert offline.step().frame.audio_time == 5.0
    assert calls == [5.0]


def test_present_is_made_once_and_counted(make, flat) -> None:
    stats = renderer.target_pool().stats
    before = stats.bytes
    run = make(lambda t: flat)
    assert stats.bytes - before == 8 * 4 * 16
    run.step()
    created, present = stats.created, run.present
    renderer.cleanup_texture_cache()  # as between two offline runs: the runner keeps its picture
    assert value(present) == 0.0
    run.step()
    assert run.present is present
    assert stats.created == created + 2  # the module's pass, anew
    run.step()
    assert stats.created == created + 2


# -- errors --------------------------------------------------------------------


def _faulty(flat: FlatModule) -> Callable:
    def tick(t: float) -> BaseAVModule:
        if 10 <= t <= 19:
            raise ValueError("broken patch")
        return flat

    return tick


def test_live_errors_keep_the_last_good_picture_and_are_reported_once(make, flat, errors) -> None:
    run = make(_faulty(flat))
    results = []
    for index in range(22):
        results.append(run.step())
        assert value(results[-1].texture) == (9.0 if 10 <= index <= 19 else index)

    failed = [index for index, result in enumerate(results) if result.error is not None]
    assert failed == list(range(10, 20))
    assert results[12].error.code == "PATCH_TICK_FAILED"
    assert len(errors) == 1 and "broken patch" in errors[0] and "test_runner.py:" in errors[0]


def test_offline_errors_are_raised_with_file_and_line(make, flat) -> None:
    tick = _faulty(flat)
    run = make(tick, OfflineClock(9.0, 1), mode="offline")
    run.step()
    with pytest.raises(ObliqueError) as caught:
        run.step()

    line = tick.__code__.co_firstlineno + 2
    assert caught.value.to_dict() == {
        "code": "PATCH_TICK_FAILED",
        "message": "ValueError: broken patch",
        "hint": "Fix the line shown.",
        "file": __file__,
        "line": line,
        "details": {"exception": "ValueError"},
    }
    assert isinstance(caught.value.__cause__, ValueError)
    assert frame.frame_serial() is None


def test_an_error_is_reported_again_only_after_it_cleared(make, flat, errors) -> None:
    def tick(t: float) -> BaseAVModule:
        if t in (0, 2, 5):
            raise ValueError("one")
        if t in (1, 3):
            raise ValueError("two")
        return flat

    run = make(tick)
    counts = []
    for _ in range(6):
        run.step()
        counts.append(len(errors))
    assert counts == [1, 2, 2, 2, 2, 3]

    # A replacement that fails in the same place is news.
    run.patch = ObliquePatch(tick_callback=tick)
    run.clock = OfflineClock(5.0, 1)
    run.step()
    assert len(errors) == 4


def test_library_and_engine_frames_are_not_blamed(make, flat, errors) -> None:
    def tick(t: float) -> BaseAVModule:
        np.zeros(2).reshape(3)
        return flat

    failure = make(tick).step().error
    assert (failure.file, failure.line) == (__file__, tick.__code__.co_firstlineno + 1)

    flat.params = None
    flat.prepare_uniforms = lambda t: {"u_value": flat._resolve_param(_raises)}
    failure = make(lambda t: flat).step().error
    assert (failure.file, failure.line) == (__file__, _raises.__code__.co_firstlineno + 1)


def _raises() -> float:
    raise ValueError("parameter")


def test_an_error_with_its_own_code_but_no_place_gets_one(make, errors) -> None:
    def tick(t: float) -> BaseAVModule:
        raise ObliqueError("MEDIA_NOT_FOUND", "no picture")

    failure = make(tick).step().error
    assert (failure.code, failure.file) == ("MEDIA_NOT_FOUND", __file__)
    assert failure.line == tick.__code__.co_firstlineno + 1


def test_an_error_with_its_own_code_keeps_it(make, errors) -> None:
    def tick(t: float) -> BaseAVModule:
        raise ObliqueError("SHADER_COMPILE", "bad shader", file="a.frag", line=3)

    assert make(tick).step().error.code == "SHADER_COMPILE"
    assert "a.frag:3" in errors[0]
    with pytest.raises(ObliqueError, match="bad shader"):
        make(tick, mode="offline").step()


def test_before_the_first_good_frame_the_picture_is_black(make, flat, errors) -> None:
    run = make(lambda t: None)
    assert value(run.present) == 0.0
    result = run.step()
    assert result.error is not None and value(result.texture) == 0.0


def test_interrupts_get_through_and_close_the_frame(make, flat) -> None:
    def tick(t: float) -> BaseAVModule:
        if t == 0:
            raise KeyboardInterrupt
        return flat

    run = make(tick)
    with pytest.raises(KeyboardInterrupt):
        run.step()
    assert frame.frame_serial() is None
    assert run.step().error is None


def test_the_next_frame_starts_from_a_clean_gl_state(make, gpu, flat, errors) -> None:
    own = gpu.framebuffer([gpu.texture((2, 2), 4)])
    states = []

    def tick(t: float) -> BaseAVModule:
        states.append((gpu.fbo is own, gpu.viewport))
        if t == 1:
            own.use()
            gpu.viewport = (1, 1, 1, 1)
            raise ValueError("left its framebuffer bound")
        return flat

    run = make(tick)
    for _ in range(3):
        run.step()
    assert states == [(False, (0, 0, *SIZE))] * 3
    assert value(run.present) == 2.0


def test_a_resize_during_an_error_keeps_the_picture(make, flat, errors) -> None:
    run = make(lambda t: None if t == 1 else flat, OfflineClock(4.0, 1))
    run.step()
    run.clock = OfflineClock(1.0, 1)
    run.size = (6, 2)
    run.step()
    assert (run.present.size, value(run.present)) == (SIZE, 4.0)
    run.step()
    assert (run.present.size, value(run.present)) == ((6, 2), 2.0)


def test_after_an_error_in_a_nested_pass_the_next_frame_matches_its_golden(make, monkeypatch, errors) -> None:
    size = (golden.WIDTH, golden.HEIGHT)
    run = make(
        golden.load_reference("ref_nested")(*size).tick_callback, OfflineClock(12 / golden.FPS, golden.FPS), size
    )
    draw = renderer.render_fullscreen_quad
    passes = []

    def breaks_in_the_third_pass(*args):
        passes.append(args[1])
        if len(passes) == 3:
            raise ValueError("nested pass")
        return draw(*args)

    run.step()
    for _ in range(2):
        passes.clear()
        monkeypatch.setattr(renderer, "render_fullscreen_quad", breaks_in_the_third_pass)
        assert run.step().error is not None
        assert "bloom" in passes[-1]
    monkeypatch.setattr(renderer, "render_fullscreen_quad", draw)

    result = run.step()
    assert result.error is None and result.frame.t == 15 / golden.FPS
    pixels = np.frombuffer(result.texture.read(), dtype=np.float32).reshape(*size[::-1], 4)[::-1, :, :3]
    actual = np.round(np.clip(pixels, 0.0, 1.0) * 255).astype(np.uint8)
    expected = golden.load_frame(golden.golden_path(golden.current_platform(), "ref_nested", 15))
    assert golden.diff(expected, actual).matches
    assert len(errors) == 1


def test_a_live_file_is_heard_up_to_the_frame_and_runs_on_without_playback(make, flat, tmp_path) -> None:
    path = tmp_path / "one_second.wav"
    sf.write(path, np.full((1000, 1), 0.5), 1000, subtype="FLOAT")
    audio = AudioFileInput(str(path))
    audio.start()
    times = iter([10.0, 10.5, 10.6, 12.0])
    run = make(lambda t: flat, LiveClock(now=lambda: next(times)), source=audio)

    run.step()
    audio.timeline.seek(800)  # playback is ahead of the picture: left alone
    assert (run.step().frame.audio_time, audio.timeline.head_time) == (0.5, 0.8)
    audio.timeline.seek(0)  # nothing plays it: the file follows the frames
    assert (run.step().frame.audio_time, audio.timeline.head_time) == pytest.approx((0.6, 0.6))
    assert audio.peek().mean() == 0.5
    # Past the end it goes on, in silence.
    assert (run.step().frame.audio_time, audio.timeline.head_time) == (2.0, 2.0)
    assert not audio.timeline.read_between(1.0, 2.0).any()


def test_the_faulty_reference_patch_fails_from_5_to_8_seconds(make, errors) -> None:
    assert golden.FAULTY_PATCH not in golden.reference_names()
    patch = golden.load_reference(golden.FAULTY_PATCH)(*SIZE)
    run = make(patch.tick_callback)
    assert [run.step().error is not None for _ in range(10)] == [5 <= t < 8 for t in range(10)]
    assert len(errors) == 1 and "ref_faulty.py:" in errors[0]


# -- one loop ------------------------------------------------------------------


def test_the_patch_tick_is_called_from_one_place() -> None:
    calls = []
    for folder in ("oblique", "projects", "tools"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("tick", "tick_callback"):
                        calls.append((path.relative_to(ROOT).as_posix(), node.func.attr))

    assert sorted(calls) == [("oblique/core/oblique_patch.py", "tick_callback"), ("oblique/core/runner.py", "tick")]
