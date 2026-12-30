"""The output stage: ``master.level``, blackout, freeze and panic."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import glfw
import numpy as np
import pytest
import soundfile as sf

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.control import actions
from oblique.control.show import Show
from oblique.core import output_stage, renderer, window_keys
from oblique.core.errors import ObliqueError
from oblique.core.param_store import ParamStore
from oblique.core.patch_loader import load_patch
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context

REFERENCE = Path(__file__).resolve().parents[1] / "reference_patches"
SIZE = (64, 36)
FPS = 20  # a frame is a third of the default fade


@pytest.fixture
def make(gpu) -> Iterator[Callable[..., FrameRunner]]:
    renderer.set_ctx(gpu)
    made = []

    def build(patch: ObliquePatch | str = "ref_feedback", start: float = 0.0, **options) -> FrameRunner:
        store = ParamStore()
        store.register("level", group="master", default=1.0)
        if isinstance(patch, str):
            with store.rebuild():
                patch = load_patch(str(REFERENCE / f"{patch}.py"), *SIZE).patch
        clock = OfflineClock(start, FPS)
        made.append(FrameRunner(patch, clock, store=store, mode="offline", ctx=gpu, size=SIZE, **options))
        return made[-1]

    yield build
    for each in made:
        each.release()
    renderer.cleanup_texture_cache()
    renderer.cleanup_shader_cache()


def draw(runner: FrameRunner, frames: int = 1) -> np.ndarray:
    """The colours of the output after *frames* more."""
    for _ in range(frames):
        result = runner.step()
    return read_pixels(result.texture)[..., :3].copy()


def test_an_untouched_output_is_present_itself(make) -> None:
    runner = make()
    assert runner.step().texture is runner.present


def test_blackout_fades_to_black_and_back(make) -> None:
    runner, same = make(), make()
    draw(runner, 5), draw(same, 5)
    runner.stage.blackout(True)

    fading = [draw(runner) for _ in range(3)]
    shown = [draw(same) for _ in range(3)]
    np.testing.assert_allclose(fading[0], shown[0] * 2 / 3, atol=2e-3)
    np.testing.assert_allclose(fading[1], shown[1] / 3, atol=2e-3)
    assert fading[2].max() == 0.0
    assert read_pixels(runner.present)[..., :3].max() > 0.5  # what frame.grab reads is not dimmed

    runner.stage.blackout(False)
    np.testing.assert_array_equal(draw(runner, 3), draw(same, 3))


def test_master_level_scales_the_output_and_a_blackout_returns_to_it(make) -> None:
    runner, same = make(), make()
    runner.store.set("master.level", 0.5)
    half = draw(runner, 3)
    np.testing.assert_allclose(half, draw(same, 3) * 0.5, atol=2e-3)
    assert half.max() > 0.2

    runner.stage.blackout(True, 0.0)
    assert draw(runner).max() == 0.0
    runner.stage.blackout(False, 0.0)
    np.testing.assert_allclose(draw(runner), draw(same, 2) * 0.5, atol=2e-3)


def test_a_fade_goes_on_while_patch_time_stands_still(make) -> None:
    runner = make()
    draw(runner, 2)
    runner.stage.blackout(True)
    for _ in range(3):
        runner.clock.seek(1.0, dt=0.0)
        picture = draw(runner)
    assert picture.max() == 0.0


def test_freeze_holds_present_while_the_patch_and_its_analysis_go_on(make, tmp_path) -> None:
    rate = 44_100
    time = np.arange(rate // 4) / rate
    kick = 0.8 * np.sin(2 * np.pi * (50 * time + 4 * (1 - np.exp(-time / 0.035)))) * np.exp(-time / 0.08)
    track = np.zeros(3 * rate)
    for start in range(rate // 4, 3 * rate - rate // 2, rate // 2):
        track[start : start + len(kick)] = kick
    sf.write(tmp_path / "kicks.wav", track, rate)
    audio = AudioFileInput(str(tmp_path / "kicks.wav"))
    features = AudioFeatures(audio)
    cube = RotatingCube(RotatingCubeParams(width=SIZE[0], height=SIZE[1], speed=3.0))
    kicks: list[int] = []

    def tick(t: float):
        kicks.append(features.kick_count)
        return cube

    audio.start()
    try:
        runner = make(ObliquePatch(audio_output=audio, tick_callback=tick), source=audio)
        held = draw(runner, FPS)
        runner.stage.frozen = True
        for _ in range(FPS):
            np.testing.assert_array_equal(draw(runner), held)
        assert runner.last.frame.index == 2 * FPS - 1
        assert kicks[-1] > kicks[FPS - 1]

        runner.stage.frozen = False
        assert not np.array_equal(draw(runner), held)
    finally:
        audio.stop()


@pytest.mark.parametrize("frames_blacked_out", [0, 4])
def test_after_a_panic_the_trails_are_as_from_a_fresh_start(make, frames_blacked_out) -> None:
    runner = make()
    stale = draw(runner, 10)
    runner.stage.frozen = True
    runner.panic()
    assert not runner.stage.frozen
    assert read_pixels(runner.present)[..., :3].max() == 0.0
    if frames_blacked_out:
        assert draw(runner, frames_blacked_out).max() == 0.0  # it stays until released
    runner.stage.blackout(False, 0.0)

    fresh = make(start=10 / FPS)
    after = draw(runner)
    np.testing.assert_array_equal(after, draw(fresh, frames_blacked_out + 1))
    assert not np.array_equal(after, stale)


def test_blackout_works_while_the_patch_fails(make) -> None:
    cube = RotatingCube(RotatingCubeParams(width=SIZE[0], height=SIZE[1]))
    broken = []
    runner = make(ObliquePatch(tick_callback=lambda t: broken[0] if broken else cube))
    runner.mode = "live"
    assert draw(runner, 2).max() > 0
    broken.append(None)
    runner.stage.blackout(True, 0.0)
    result = runner.step()
    assert result.error is not None and read_pixels(result.texture)[..., :3].max() == 0.0


def _break_the_output_shader(monkeypatch, tmp_path, how: str) -> None:
    source = "this is not GLSL"
    if how == "draws not":  # it compiles, and refuses the value it is given
        source = (
            "#version 330 core\nuniform sampler2D u_texture; uniform vec2 u_gain; out vec4 color;\n"
            "void main() { color = texelFetch(u_texture, ivec2(0), 0) * u_gain.x * u_gain.y; }"
        )
    (tmp_path / "output.frag").write_text(source)
    monkeypatch.setattr(output_stage, "_OUTPUT_SHADER", str(tmp_path / "output.frag"))


@pytest.mark.parametrize("how", ["compiles not", "draws not"])
def test_a_broken_output_shader_leaves_the_show_and_the_blackout(make, monkeypatch, tmp_path, how) -> None:
    logged: list[str] = []
    monkeypatch.setattr(output_stage, "error", logged.append)
    _break_the_output_shader(monkeypatch, tmp_path, how)
    runner, same = make(), make()
    runner.mode = "live"
    runner.stage.prepare(runner.present)
    np.testing.assert_array_equal(draw(runner, 3), draw(same, 3))

    runner.stage.blackout(True)
    assert draw(runner).max() == 0.0  # at once, without the fade
    assert draw(runner, 4).max() == 0.0
    runner.stage.blackout(False)
    np.testing.assert_array_equal(draw(runner), draw(same, 6))
    runner.panic()
    assert draw(runner).max() == 0.0
    runner.stage.blackout(False, 0.0)
    runner.store.set("master.level", 0.0)
    assert draw(runner).max() == 0.0
    runner.store.set("master.level", 0.5)
    assert draw(runner).max() > 0.0  # undimmed is better than nothing
    assert len(logged) == 1


def test_offline_a_broken_output_shader_is_raised(make, monkeypatch, tmp_path) -> None:
    _break_the_output_shader(monkeypatch, tmp_path, "compiles not")
    runner = make()
    runner.store.set("master.level", 0.5)
    with pytest.raises(ObliqueError):
        runner.step()


def test_a_warmed_up_frame_creates_nothing_whatever_the_output_does(make) -> None:
    runner = make()
    runner.stage.prepare(runner.present)
    draw(runner, 3)
    stats = renderer.target_pool().stats
    created, alive = stats.created, stats.alive

    for on in (True, False):
        runner.stage.blackout(on)
        draw(runner, 4)
    runner.panic()
    draw(runner, 2)
    assert (stats.created, stats.alive) == (created, alive)


def test_the_output_follows_the_size(make) -> None:
    runner = make()
    runner.stage.prepare(runner.present)
    runner.size = (32, 18)
    draw(runner)
    created = renderer.target_pool().stats.created
    runner.stage.blackout(True, 0.0)
    result = runner.step()
    assert result.texture.size == (32, 18)
    assert renderer.target_pool().stats.created == created


def test_a_show_has_the_methods_actions_status_and_keys(monkeypatch) -> None:
    create_gpu_context().release()
    callbacks = {}
    monkeypatch.setattr(glfw, "set_key_callback", callbacks.__setitem__)
    seen: list[tuple] = []
    returned = []

    with Show(str(REFERENCE / "ref_feedback.py"), control=False) as show:
        loaded = show.load(SIZE)
        engine = HeadlessEngine(loaded.patch, *SIZE, clock=OfflineClock(0.0, FPS), paced=False)
        engine.window = "window"

        def press(key: int, mods: int = 0, action: int = glfw.PRESS) -> None:
            callbacks["window"]("window", key, 0, action, mods)

        def refused(**params) -> str:
            with pytest.raises(ObliqueError) as error:
                show.server.call("blackout", **params)
            return error.value.code

        def initial_scene() -> None:
            seen.append("initial scene")

        steps = [
            lambda: returned.append(show.server.call("blackout", fade_s=0)),
            lambda: returned.append((refused(on=1), refused(fade_s=-1))),
            lambda: returned.append(show.server.call("blackout", on=False, fade_s=0)),
            lambda: returned.append(actions.run_action("freeze")),
            lambda: press(glfw.KEY_F),
            lambda: press(glfw.KEY_B),
            lambda: press(glfw.KEY_B, action=glfw.REPEAT),
            lambda: press(glfw.KEY_ESCAPE),
            lambda: press(glfw.KEY_B, glfw.MOD_CAPS_LOCK),
            lambda: (setattr(show.runner, "to_initial_scene", initial_scene), press(glfw.KEY_F)),
            lambda: press(glfw.KEY_P, glfw.MOD_CONTROL),
            lambda: returned.append(show.server.call("panic")),
            lambda: show.quit(),
        ]

        def script(dt: float) -> None:
            status = show.server.status
            stage = show.runner.stage
            assert (status["blackout"], status["frozen"]) == (stage.blacked_out, stage.frozen)
            seen.append((stage.blacked_out, stage.frozen))
            steps.pop(0)()

        show.on_frame(script)
        show.run(engine, sound=False)
        assert "master.level" in show.store
        assert {"blackout", "freeze", "panic"} <= set(actions.action_names())

    assert not steps
    assert returned == [
        {"blackout": True},
        ("USAGE_ERROR", "USAGE_ERROR"),
        {"blackout": False},
        {"frozen": True},
        {"blackout": True, "frozen": False},
    ]
    states = [state for state in seen if state != "initial scene"]
    off, black, frozen = (False, False), (True, False), (False, True)
    assert states == [off, black, black, off, frozen, off, black, black, black, off, frozen, black, black]
    assert seen.count("initial scene") == 2


def test_window_keys(monkeypatch) -> None:
    assert window_keys.action_for(glfw.KEY_B, glfw.MOD_NUM_LOCK) == "blackout"
    assert window_keys.action_for(glfw.KEY_F, 0) == "freeze"
    assert window_keys.action_for(glfw.KEY_P, glfw.MOD_CONTROL) == "panic"
    for key, mods in [(glfw.KEY_ESCAPE, 0), (glfw.KEY_P, 0), (glfw.KEY_B, glfw.MOD_SHIFT), (glfw.KEY_Q, 0)]:
        assert window_keys.action_for(key, mods) is None

    callbacks, logged = [], []
    monkeypatch.setattr(glfw, "set_key_callback", lambda window, callback: callbacks.append(callback))
    monkeypatch.setattr(window_keys, "error", logged.append)

    def fails(name: str) -> None:
        raise RuntimeError("no")

    window_keys.listen(object(), fails)
    callbacks[0](None, glfw.KEY_B, 0, glfw.PRESS, 0)  # raising here would end the show
    assert logged == ["The key for 'blackout' failed: RuntimeError: no"]


def test_an_action_can_take_a_name(monkeypatch) -> None:
    monkeypatch.setattr(actions, "_actions", {})
    actions.register_action("preset.load", lambda name: f"loaded {name}")

    assert actions.run_action("preset.load", name="drop") == "loaded drop"
