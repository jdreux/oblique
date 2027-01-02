"""The pictures of a light path taken from a running patch."""

import numpy as np
import pytest

from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.core import renderer
from oblique.core.light_path import PathReader
from oblique.core.live_path import SMALL_EVERY, LivePath
from oblique.core.param_store import ParamStore, use_store
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams
from tests.conftest import create_gpu_context

SIZE = (320, 180)


@pytest.fixture
def ctx():
    context = create_gpu_context()
    renderer.set_ctx(context)
    yield context
    renderer.cleanup_texture_cache()
    renderer.cleanup_shader_cache()
    context.release()


def chain():
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    features = AudioFeatures(audio)
    size = {"width": SIZE[0], "height": SIZE[1]}
    ring = ShapesModule(ShapesParams(**size, name="ring", radius=lambda: 0.2 + 0.2 * features.kick))
    dot = ShapesModule(ShapesParams(**size, name="dot", radius=0.1, center=(0.4, 0.1)))
    light = ring.mix(dot, amount=1.0, op=CompositeOp.ADD).to(FeedbackModule, feedback_strength=0.8).finish()
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: light)


def runner_of(ctx, patch=None):
    patch = patch or chain()
    return FrameRunner(patch, OfflineClock(0.4, 30), patch.audio_output, mode="offline", ctx=ctx, size=SIZE)


def picture(frame, name, cell):
    sheet, data = frame.sheets[name]
    (width, height), (row, column) = sheet.cell, divmod(cell, sheet.columns)
    pixels = np.frombuffer(data, np.uint8).reshape(sheet.size[1], sheet.size[0], 4)
    return pixels[row * height : (row + 1) * height, column * width : (column + 1) * width, :3]


def test_the_pictures_are_those_of_the_stills_and_the_frames_stay_the_same(ctx):
    plain, watched, still = runner_of(ctx), runner_of(ctx), runner_of(ctx)
    path = LivePath(ctx, renderer.target_pool())
    watched.observer = path.frame
    for _ in range(9):  # the last has an even number, and so all sheets
        before = read_pixels(plain.step().texture)
        np.testing.assert_array_equal(before, read_pixels(watched.step().texture))
        frame = path.collect()
        reader = PathReader(still.clock.next()[0], still_width=SIZE[0])
        still.clock.seek(frame.t)
        with reader.reading():
            still.step()
    steps = reader.path().steps
    assert [step.name for step in path.steps] == [step.name for step in steps]
    assert frame.sheets["path"][0].cells[-1] == [len(steps) - 1]  # bloom and grade are one picture
    for cell, (step,) in enumerate(frame.sheets["path"][0].cells):
        difference = np.abs(picture(frame, "path", cell).astype(int) - steps[step].still)
        assert difference.max() <= 2, steps[step].name
    assert path.collect() is None


def test_the_path_tells_what_the_sound_moves_and_what_has_trails(ctx):
    runner, path = runner_of(ctx), LivePath(ctx, renderer.target_pool())
    assert path.to_dict() is None
    runner.observer = path.frame
    path.chosen = ["ring"]
    for _ in range(3):
        runner.step()
    data = path.to_dict()
    ring = next(step for step in data["steps"] if step["name"] == "ring")
    assert ring["sound"] == [{"field": "radius", "features": ["kick"]}]
    assert data["trails"] == ["feedback"] and data["aspect"] == pytest.approx(16 / 9)
    version = path.version
    for _ in range(5):
        runner.step()
    assert path.version == version
    level = chain().tick(0.0).to(LevelModule)
    runner.patch = ObliquePatch(tick_callback=lambda t: level)
    runner.step()
    assert path.version == version + 1


def test_the_chosen_step_is_in_every_frame_and_alone_if_asked(ctx):
    runner, path = runner_of(ctx), LivePath(ctx, renderer.target_pool())
    runner.observer = path.frame
    seen = []
    for _ in range(2 * SMALL_EVERY):
        runner.step()
        seen.append(set(path.collect().sheets))
    assert seen == [{"path", "chosen"}, {"chosen"}] * 2
    path.chosen = ["ring", "dot"]
    for _ in range(2):
        runner.step()
    path.collect()
    runner.step()
    assert path.collect().chosen == ["ring", "dot"]
    path.alone = True
    for _ in range(SMALL_EVERY):
        runner.step()
        assert set(path.collect().sheets) == {"chosen"}


def test_it_makes_nothing_new_once_it_runs_and_frees_what_it_made(ctx):
    runner, path = runner_of(ctx), LivePath(ctx, renderer.target_pool())
    for _ in range(3):
        runner.step()
    stats = renderer.target_pool().stats
    alive = stats.alive
    runner.observer = path.frame
    for _ in range(3):
        runner.step()
    created = stats.created
    for _ in range(4):
        runner.step()
    assert stats.created == created
    runner.observer = None
    path.release()
    assert stats.alive == alive


def test_a_failure_of_the_copying_does_not_reach_the_show(ctx, monkeypatch):
    runner, path = runner_of(ctx), LivePath(ctx, renderer.target_pool())
    runner.observer = path.frame
    monkeypatch.setattr(path, "_plan", lambda chosen: 1 / 0)
    for _ in range(2):
        assert runner.step().error is None
    assert path.collect() is None


def test_a_module_of_a_stack_comes_with_the_others_of_the_stack(ctx):
    runner, path = runner_of(ctx), LivePath(ctx, renderer.target_pool())
    runner.observer = path.frame
    path.chosen = ["bloom"]
    runner.step()
    frame = path.collect()
    names = [step.name for step in path.steps]
    assert frame.chosen == ["bloom"]
    assert frame.sheets["members"][0].cells == [[names.index("bloom")], [names.index("grade")]]
    assert frame.sheets["chosen"][0].cells == [[names.index("bloom")]]


def test_a_function_may_give_both_numbers_of_a_pair(ctx):
    size = {"width": SIZE[0], "height": SIZE[1]}
    with use_store(ParamStore()):
        dot = ShapesModule(ShapesParams(**size, name="dot", radius=0.1, center=lambda: (0.4, 0.1)))
    runner = runner_of(ctx, ObliquePatch(tick_callback=lambda t: dot))
    path = LivePath(ctx, renderer.target_pool())
    runner.observer = path.frame
    path.chosen = ["dot"]
    for _ in range(3):
        runner.step()
    values = {value.name: value.value for value in path.steps[0].values}
    assert (values["center.x"], values["center.y"]) == (0.4, 0.1)
