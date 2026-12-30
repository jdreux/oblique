"""``oblique light-path``: what is read from a patch, that reading changes nothing, and how it is laid out."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from oblique import AudioFeatures, AudioFileInput
from oblique.core.errors import ObliqueError
from oblique.core.light_path import LightPath, Link, PathReader, Sound, Step
from oblique.core.light_path_picture import FINISH, SOUND, _Picture, draw_path, fold
from oblique.core.listening import reporting_reads
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.processing.score import Score
from oblique.toolkit import light_path
from oblique.toolkit.session import open_renderer
from tests.conftest import create_gpu_context

SMALL = {"width": 96, "height": 54}
PATCH = """\
from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width, height):
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    features = AudioFeatures(audio)
    size = {"width": width, "height": height}
    ring = ShapesModule(ShapesParams(**size, name="ring", radius=lambda: 0.1 + 0.2 * features.kick))
    dot = ShapesModule(ShapesParams(**size, name="dot", radius=0.05))
    trail = ring.to(FeedbackModule, name="trail", feedback_strength=0.9)
    both = trail.mix(dot, op=CompositeOp.LIGHT, name="both")
    last = both.to(LevelModule, name="level").finish()

    def tick(t):
        dot.params.radius = 0.05 + 0.01 * t
        return last

    return ObliquePatch(audio_output=audio, tick_callback=tick)
"""


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def patch(tmp_path, monkeypatch, require_gpu) -> str:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "patch.py").write_text(PATCH)
    return str(tmp_path / "patch.py")


def step(name: str, module: str, *sources: str, **kw) -> Step:
    values = {"output": "linear", "empty_inputs": [], "sound": [], "moves": []} | kw
    return Step(
        name, module, inputs=[Link(s, "input") for s in sources], still=np.zeros((9, 16, 3), np.uint8), **values
    )


def test_modules_links_and_sound_are_read(patch):
    result = light_path(patch=patch, t=1.0, module="trail", **SMALL)
    steps = {each["name"]: each for each in result.steps}
    assert [*steps][-2:] == ["bloom", "grade"]
    assert steps["ring"]["sound"] == [{"field": "radius", "features": ["kick"]}]
    assert steps["ring"]["moves"] == []
    assert (steps["dot"]["sound"], steps["dot"]["moves"]) == ([], ["radius"])  # set in tick: the source is not seen
    assert steps["both"]["inputs"] == [
        {"source": "trail", "field": "top_texture"},
        {"source": "dot", "field": "bottom_texture"},
    ]
    assert steps["level"]["output"] == "linear"
    assert steps["grade"]["output"] == "display"
    assert Image.open(result.path).height > 300
    assert Image.open(result.module_path).size == (96, 54)


def test_reading_does_not_change_the_frames(patch):
    with open_renderer(patch, warmup=0.5, **SMALL) as renderer:
        plain = renderer.render_single(1.0)
    with open_renderer(patch, warmup=0.5, **SMALL) as renderer:
        reader = PathReader(1.0)
        with reader.reading():
            watched = renderer.render_single(1.0)
    np.testing.assert_array_equal(plain, watched)
    last = reader.path().steps[-1].still
    np.testing.assert_allclose(last, watched[:, :, :3] * 255, atol=0.51)  # the picture as it is


def test_an_unknown_module_names_those_drawn(patch):
    with pytest.raises(ObliqueError, match="nothing") as failure:
        light_path(patch=patch, t=0.1, module="nothing", **SMALL)
    assert failure.value.code == "MODULE_UNKNOWN"
    assert "trail" in failure.value.hint


def test_only_the_feature_that_was_asked_for_is_reported():
    heard: list[str] = []
    features = AudioFeatures(AudioFileInput(str(ensure_test_audio("groove"))))
    score = Score(features)
    with reporting_reads(heard.append):
        _ = features.kick, features.beat_phase, score.chord
    _ = features.bass
    assert heard == ["kick", "beat_phase", "chord"]


def test_bloom_and_grade_are_one_step():
    steps = [step("a", "ShapesModule"), step("bloom", "BloomModule", "a"), step("grade", "GradeModule", "bloom")]
    assert [node.title for node in fold(steps)] == ["a", FINISH]
    assert len(fold(steps, everything=True)) == 3


def many(count: int) -> list[Step]:
    """*count* shapes, each moved, then mixed one after another."""
    steps, before = [], None
    for n in range(count):
        steps += [step(f"s{n}", "ShapesModule"), step(f"t{n}", "TransformModule", f"s{n}")]
        if before is None:
            before = f"t{n}"
        else:
            steps.append(step(f"c{n}", "CompositeModule", f"t{n}", before))
            before = f"c{n}"
    return steps


def test_a_large_patch_folds_steps_of_a_kind():
    nodes = fold(many(12))
    assert [node.title for node in nodes] == ["12 Shapes", "12 Transform", "11 Composite"]
    assert [node.inputs for node in nodes] == [[], [0], [1]]
    assert len(fold(many(4))) == 11  # few enough to show


@pytest.mark.parametrize("steps", [many(4), many(8)], ids=["small", "all"])
def test_stills_never_overlap(steps):
    picture = _Picture(fold(steps, everything=True), "")
    place = picture._place()
    for row in picture.rows:
        for left, right in zip(row, row[1:]):
            room = (picture.width_of(left) + picture.width_of(right)) / 2
            assert place[right] - place[left] >= room


def test_violet_is_only_for_the_sound():
    def violet(**kw) -> int:
        image = np.asarray(draw_path(LightPath([step("a", "ShapesModule", **kw)]), "title")).astype(int)
        return int((np.abs(image - SOUND).sum(axis=2) < 30).sum())

    assert violet(moves=["radius"]) == 0
    assert violet(sound=[Sound("radius", ["kick"])]) > 0


def test_a_module_that_listens_by_itself(require_gpu, tmp_path):
    root = Path(__file__).resolve().parents[2]
    result = light_path(
        patch=str(root / "projects/umbra/patch.py"), t=0.5, audio="test:groove", out_dir=str(tmp_path), **SMALL
    )
    assert result.steps[0]["sound"][0]["field"] is None
    assert "spectrum" in result.steps[0]["sound"][0]["features"]
