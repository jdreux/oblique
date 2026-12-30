"""Scenes and crossfades: the patch, the fade, the socket methods and the tools."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import oblique
from oblique import ObliquePatch, Scene, cli
from oblique.control import actions
from oblique.control.show import Show
from oblique.core import presets, renderer
from oblique.core.errors import ExitCode, ObliqueError
from oblique.core.param_store import ParamStore, use_store
from oblique.core.patch_loader import load_patch
from oblique.core.reload import Reloader
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from oblique.testing.headless_show import HeadlessEngine
from oblique.toolkit.sheet import contact_sheet
from tests.conftest import create_gpu_context

SIZE = (64, 36)
FPS = 20

PATCH = """
from oblique import ObliquePatch, Scene
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams


def oblique_patch(width, height):
    def cube(name, **values):
        return RotatingCube(RotatingCubeParams(width=width, height=height, name=name, **values))

    trails = cube("a", cube_size=0.6).to(FeedbackModule, name="trails", feedback_strength=0.9)
    big = cube("b", cube_size=0.3, speed=2.0).to(LevelModule, name="level", invert=True)
    third = cube("c", cube_size=0.45, edge_width=6.0)
    return ObliquePatch(scenes={"one": trails, "two": Scene(big), "three": Scene(third, fade_s=0.5)})
"""


@pytest.fixture(autouse=True)
def own_shaders():
    """Compiled shaders are cached across GL contexts, and these tests use several."""
    renderer.cleanup_shader_cache()
    yield
    renderer.cleanup_shader_cache()


@pytest.fixture
def patch_file(tmp_path) -> Path:
    path = tmp_path / "looks.py"
    path.write_text(PATCH)
    return path


@pytest.fixture
def make(gpu, patch_file) -> Iterator[Callable[..., FrameRunner]]:
    renderer.set_ctx(gpu)
    made = []

    def build() -> FrameRunner:
        store = ParamStore()
        with store.rebuild():
            patch = load_patch(str(patch_file), *SIZE).patch
        made.append(FrameRunner(patch, OfflineClock(0.0, FPS), store=store, mode="offline", ctx=gpu, size=SIZE))
        return made[-1]

    yield build
    for each in made:
        each.release()
    renderer.cleanup_texture_cache()


def draw(runner: FrameRunner, frames: int = 1) -> np.ndarray:
    for _ in range(frames):
        result = runner.step()
    return read_pixels(result.texture)[..., :3].copy()


def renders(runner: FrameRunner, scene: str) -> int:
    return runner.patch.scenes[scene].module._frame_index


def test_a_patch_has_a_tick_callback_or_scenes(patch_file) -> None:
    module = object()
    with pytest.raises(ValueError):
        ObliquePatch()
    with pytest.raises(ValueError):
        ObliquePatch(lambda t: module, scenes={"a": module})
    with pytest.raises(ValueError):
        ObliquePatch(scenes={})
    with pytest.raises(ValueError):
        ObliquePatch(scenes={"a": module}, initial="b")
    patch = ObliquePatch(scenes={"a": module, "b": Scene(module, fade_s=2.0)}, initial="b")
    assert patch.tick(0.0) is module and patch.scenes["a"] == Scene(module)


def test_the_middle_of_a_linear_fade_is_an_even_mix(make) -> None:
    runner, first, second = make(), make(), make()
    second.start_scene("two")
    for each in (runner, first, second):
        draw(each, 3)
    # The scene faded to starts with the fade, so its own run must have drawn it as often.
    second = make()
    second.start_scene("two")
    second.restart(OfflineClock(3 / FPS, FPS))

    runner.go("two", fade_s=0.5, curve="linear")
    assert runner.scene == "two"
    start = draw(runner)
    np.testing.assert_allclose(start, draw(first), atol=2e-3)
    middle = draw(runner, 5)
    from_one, to_two = draw(first, 5), draw(second, 6)

    assert np.abs(from_one - to_two).max() > 0.5
    np.testing.assert_allclose(middle, (from_one + to_two) / 2, atol=3e-3)


def test_after_a_fade_the_old_scene_is_not_drawn_and_nothing_is_made(make) -> None:
    runner = make()
    draw(runner, 3)
    runner.go("two", fade_s=0.5)
    draw(runner, 11)
    assert not runner.scenes.fading
    drawn, created = renders(runner, "one"), renderer.target_pool().stats.created

    draw(runner, 10)

    assert renders(runner, "one") == drawn
    assert renderer.target_pool().stats.created == created


def test_the_targets_of_a_scene_that_was_left_go_after_30_seconds(make) -> None:
    runner = make()
    pool = renderer.target_pool()
    draw(runner, 3)
    trails = runner.patch.scenes["one"].module.uid
    held = lambda: [key for key in pool._persistent if key[0] == trails]  # noqa: E731
    assert held()
    runner.go("two", fade_s=0.0)

    draw(runner, 29 * FPS)
    assert held()
    draw(runner, 2 * FPS)
    assert not held()

    runner.go("one", fade_s=0.0)
    draw(runner, 3)
    assert held()


def test_going_back_turns_a_fade_around_and_a_third_scene_holds_the_mix(make) -> None:
    runner = make()
    draw(runner, 2)
    runner.go("two", fade_s=1.0, curve="linear")
    draw(runner, 6)
    assert runner.scenes.mix == pytest.approx(0.25)

    runner.go("one", fade_s=1.0, curve="linear")
    draw(runner)
    assert (runner.scenes.current, runner.scenes.previous) == ("one", "two")
    assert runner.scenes.mix == pytest.approx(0.7)  # as far on as the fade would have been, seen from there

    before = draw(runner)
    runner.go("three", curve="linear")
    held = draw(runner)
    assert runner.scenes.still and runner.scenes.previous is None
    np.testing.assert_allclose(held, before, atol=2e-3)
    draw(runner, 10)  # the scene's own fade_s, 0.5 s
    assert runner.scene == "three" and not runner.scenes.fading


def test_patch_code_asks_with_oblique_go(make) -> None:
    runner = make()
    module = runner.patch.scenes["one"].module
    prepare = module.prepare_uniforms

    def asking(t: float):
        oblique.go("two", fade_s=0.0)
        return prepare(t)

    module.prepare_uniforms = asking
    oblique.go("two")  # outside a frame there is nobody to ask
    assert runner.scene == "one"
    draw(runner)
    assert runner.scene == "two"
    draw(runner)
    assert runner.scenes.current == "two"


def test_an_unknown_scene_is_an_error_that_lists_them(make) -> None:
    runner = make()
    with pytest.raises(ObliqueError) as caught:
        runner.go("four")
    assert caught.value.code == "SCENE_NOT_FOUND" and caught.value.exit_code == ExitCode.USAGE
    assert "one, two, three" in caught.value.message and runner.scene == "one"
    for bad in ({"fade_s": -1}, {"curve": "square"}):
        with pytest.raises(ObliqueError):
            runner.go("two", **bad)


def test_panic_returns_to_the_initial_scene(make) -> None:
    runner = make()
    runner.go("two", fade_s=1.0)
    draw(runner, 3)
    runner.panic()
    assert runner.scene == "one" and not runner.scenes.fading


def test_a_scene_morphs_its_preset_over_the_fade(make, patch_file) -> None:
    presets.preset_path(patch_file, "wide").parent.mkdir()
    presets.preset_path(patch_file, "wide").write_text(json.dumps({"version": 1, "values": {"b.cube_size": 0.7}}))
    runner = make()
    runner.patch.scenes["two"].preset = "wide"
    draw(runner)

    runner.go("two", fade_s=1.0)
    draw(runner, 11)
    assert runner.store.get("b.cube_size") == pytest.approx(0.5)
    draw(runner, 10)
    assert runner.store.get("b.cube_size") == pytest.approx(0.7)

    runner.patch.scenes["three"].preset = "missing"
    with pytest.raises(ObliqueError) as caught:
        runner.go("three")
    assert caught.value.code == "PRESET_NOT_FOUND" and runner.scene == "two"


def test_a_reload_in_a_fade_completes_on_the_target(gpu, patch_file) -> None:
    renderer.set_ctx(gpu)
    store = ParamStore()
    with use_store(store):
        with store.rebuild():
            loaded = load_patch(str(patch_file), *SIZE)
        runner = FrameRunner(loaded.patch, OfflineClock(0.0, FPS), store=store, ctx=gpu, size=SIZE)
        reloader = Reloader(runner, loaded, [patch_file.parent], sound=False, interval=None)
        try:
            draw(runner, 2)
            runner.go("two", fade_s=1.0)
            draw(runner, 5)
            patch_file.write_text(PATCH.replace("cube_size=0.3", "cube_size=0.35"))
            reloader.request()
            reloader.poll()
            assert runner.patch is not loaded.patch and runner.scenes.fading and runner.scene == "two"
            draw(runner, 30)
            assert runner.scene == "two" and not runner.scenes.fading and runner.last.error is None

            # A scene that cannot be drawn keeps the old patch, also when it is not the one shown
            good = runner.patch
            patch_file.write_text(PATCH.replace("fade_s=0.5", "preset='missing'"))
            reloader.request()
            reloader.poll()
            assert runner.patch is good

            # The scene shown is gone: the initial one takes over
            patch_file.write_text(PATCH.replace('"two": Scene(big), ', ""))
            reloader.request()
            reloader.poll()
            assert runner.scene == "one"
        finally:
            reloader.close()
            runner.release()
            renderer.cleanup_texture_cache()


def test_a_show_serves_scene_methods_and_the_action(patch_file) -> None:
    create_gpu_context().release()
    seen: dict = {}
    frame = [0]

    with Show(str(patch_file), control=False) as show:
        loaded = show.load(SIZE)

        def script(dt: float) -> None:
            frame[0] += 1
            if frame[0] == 1:
                seen["list"] = show.server.call("scene.list")
                seen["go"] = show.server.call("scene.go", name="two", fade_s=0.0)
                with pytest.raises(ObliqueError) as caught:
                    show.server.call("scene.go", name="four")
                seen["code"] = caught.value.code
            elif frame[0] == 3:
                seen["status"] = show.server.status["scene"]
                actions.run_action("scene.go", name="three", fade_s=0.0)
            elif frame[0] == 5:
                seen["current"] = [item["name"] for item in show.server.call("scene.list") if item["current"]]
                show.quit()

        show.on_frame(script)
        show.run(HeadlessEngine(loaded.patch, *SIZE), sound=False)

    assert [item["name"] for item in seen["list"]] == ["one", "two", "three"]
    assert seen["list"][0] == {"name": "one", "preset": None, "fade_s": None, "patterns": [], "current": True}
    assert seen["go"] == {"name": "two"} and seen["code"] == "SCENE_NOT_FOUND"
    assert seen["status"] == {"name": "two", "fading_from": None} and seen["current"] == ["three"]


def test_render_check_and_sheet_take_a_scene(patch_file, tmp_path, capsys) -> None:
    create_gpu_context().release()
    patch = str(patch_file)
    size = ["--width", "64", "--height", "36", "--warmup", "0"]
    for scene in ("one", "two"):
        args = ["render", patch, *size, "--scene", scene, "--output", str(tmp_path / f"{scene}.png")]
        assert cli.main(args) == 0
    assert (tmp_path / "one.png").read_bytes() != (tmp_path / "two.png").read_bytes()
    capsys.readouterr()
    assert cli.main(["--json", "check", patch, "--scene", "four"]) == ExitCode.USAGE
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "SCENE_NOT_FOUND"

    sheet = contact_sheet(
        patch=patch, scenes="all", columns=3, duration=1.0, width=64, height=36, warmup=0, out_dir=str(tmp_path)
    )
    assert [part["name"] for part in sheet.scenes] == ["one", "two", "three"]
    assert [frame["scene"] for frame in sheet.frames] == ["one"] * 3 + ["two"] * 3 + ["three"] * 3
    one = contact_sheet(patch=patch, scene="two", columns=3, rows=1, duration=1.0, width=64, height=36, warmup=0)
    assert one.scenes == [] and sheet.height == 3 * one.height


def test_the_panel_key_fades_to_the_scene_of_that_number() -> None:
    from oblique.core.control_tui import ControlTUI

    sent = []
    panel = SimpleNamespace(logs=SimpleNamespace(add=lambda *a: sent.append(a)))

    def send(method: str, on_result=None, **params) -> None:
        sent.append((method, params))
        if on_result is not None:
            on_result([{"name": "one"}, {"name": "two"}])

    panel.send = send
    ControlTUI.action_scene(panel, 2)
    assert sent == [("scene.list", {}), ("scene.go", {"name": "two"})]
    ControlTUI.action_scene(panel, 3)
    assert sent[-1][0] == "WARNING"
    assert {binding.key for binding in ControlTUI.BINDINGS if hasattr(binding, "key")} >= set("123456789")


@pytest.mark.extended
def test_a_scene_with_echo_or_flow_comes_back_after_its_targets_went(gpu) -> None:
    renderer.set_ctx(gpu)
    store = ParamStore()
    with store.rebuild():
        patch = load_patch("projects.demo.demo_scenes", *SIZE).patch
    runner = FrameRunner(patch, OfflineClock(0.0, FPS), store=store, mode="offline", ctx=gpu, size=SIZE)
    pool = renderer.target_pool()
    try:
        runner.prewarm()  # keeps no history of any scene
        assert not pool._persistent
        draw(runner, 3)
        held = len(pool._persistent)
        runner.go("lattice", fade_s=0.0)
        draw(runner, 31 * FPS)
        assert not pool._persistent
        for scene in ("drift", "rings"):
            runner.go(scene, fade_s=0.0)
            assert draw(runner, 3).max() > 0.1
        assert held
    finally:
        runner.release()
        renderer.cleanup_texture_cache()
