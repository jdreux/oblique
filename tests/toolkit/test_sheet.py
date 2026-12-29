"""``oblique sheet``: the layout, the audio lane, the bursts and how motion follows the sound."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from oblique import AudioFileInput
from oblique.core import contact_sheet as sheet
from oblique.core.errors import ObliqueError
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.toolkit import contact_sheet
from oblique.toolkit.registry import call
from oblique.toolkit.session import open_renderer
from tests.conftest import create_gpu_context

PATCHES = Path(__file__).resolve().parents[1] / "reference_patches"
AUDIO = str(PATCHES / "ref_audio.py")
CLICK = str(PATCHES / "ref_click.py")
GENERATIVE = str(PATCHES / "ref_generative.py")
SMALL = {"width": 64, "height": 36}


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


def ticks(image: Image.Image, rows: int) -> int:
    """Kick ticks in the lanes of a sheet: runs of their colour along each lane's bottom line."""
    pixels = np.asarray(image.convert("RGB"))
    height = image.height // rows
    found = 0
    for row in range(rows):
        line = (pixels[(row + 1) * height - 1] == sheet.KICK_COLOUR).all(axis=1)
        found += int(np.sum(line & ~np.concatenate([[False], line[:-1]])))
    return found


def test_a_groove_sheet(require_gpu, tmp_path):
    result = contact_sheet(patch=AUDIO, audio="test:groove", out_dir=str(tmp_path), **SMALL)

    image = Image.open(result.path)
    assert image.size == (result.width, result.height) == (1536, 4 * (144 + sheet.LANE_HEIGHT))
    assert len(result.frames) == 24
    length = AudioFileInput(str(ensure_test_audio("groove")))
    duration = len(length.timeline.data) / length.sample_rate
    assert [frame["time"] for frame in result.frames] == pytest.approx([i * duration / 24 for i in range(24)])
    assert result.frames[5]["is_blank"] is False
    kicks = result.audio_reactivity["kicks"]
    assert len(kicks) > 30 and ticks(image, 4) == len(kicks)
    assert "motion_profile" not in result.temporal and result.burst_paths == []


def test_motion_follows_the_click(require_gpu, tmp_path):
    result = contact_sheet(patch=CLICK, duration=8, out_dir=str(tmp_path), **SMALL)

    assert result.audio_reactivity["correlation"] > 0.3
    assert 0 <= result.audio_reactivity["lag_frames"] <= sheet.MAX_LAG


def test_a_patch_without_audio_does_not_follow_any(require_gpu, tmp_path):
    result = contact_sheet(patch=GENERATIVE, out_dir=str(tmp_path), **SMALL)

    assert result.audio_reactivity == {"correlation": 0.0, "lag_frames": 0, "kicks": []}
    assert result.frames[-1]["time"] == pytest.approx(8.0 * 23 / 24)


def test_generative_motion_does_not_follow_music_it_never_heard(require_gpu):
    with open_renderer(GENERATIVE, **SMALL) as renderer:
        run = sheet.sample_run(renderer, start=0.0, duration=20.0, fps=30, count=2)
    groove = AudioFileInput(str(ensure_test_audio("groove")))
    heard = sheet.analyse_audio(groove, [i / 30 for i in range(600)], 20.0)

    assert sheet.correlate(heard.onset, np.asarray(run.motion))[0] < 0.1


def test_bursts_are_eight_consecutive_frames(require_gpu, tmp_path):
    with open_renderer(AUDIO, audio="test:groove", **SMALL) as renderer:
        run = sheet.sample_run(renderer, start=10.0, duration=4.0, fps=30, count=4, bursts=["kicks", "13.9"])

    kicks = run.track.kicks
    firsts = [times[0] for times, _ in run.bursts]
    assert len(run.bursts) == 3 and all(10.0 <= kick < 14.0 for kick in kicks)
    for first, after in zip(firsts, [11.0, 12.4]):
        kick = next(kick for kick in kicks if kick > after)
        assert 0 <= first - kick < 1 / 30
    for times, frames in run.bursts:
        assert len(frames) == 8 and np.diff(times) == pytest.approx([1 / 30] * 7)
    assert len(run.motion) == 120  # the burst that runs past the end is not measured

    result = contact_sheet(
        patch=AUDIO, audio="test:groove", start=10.0, duration=4.0, bursts=["kicks"], out_dir=str(tmp_path), **SMALL
    )
    assert [Path(path).name for path in result.burst_paths] == ["burst_0.png", "burst_1.png"]
    assert Image.open(result.burst_paths[0]).size == (1536, 108)


def test_asking_for_kick_bursts_without_kicks_warns(require_gpu, tmp_path):
    arguments = {"patch": GENERATIVE, "duration": 0.5, "bursts": ["kicks"], "out_dir": str(tmp_path), **SMALL}
    outcome = call(contact_sheet, arguments)

    assert outcome.result.burst_paths == []
    assert [warning.message for warning in outcome.warnings] == ["No kick was heard, so bursts=kicks made no strip."]


@pytest.mark.parametrize("columns,rows,cell_width", [(6, 4, 256), (8, 4, 256), (2, 12, 640), (1, 1, 4000)], ids=str)
def test_a_sheet_is_never_longer_than_a_model_reads(columns, rows, cell_width):
    width, height = sheet.fit_cell(columns, rows, cell_width, 16 / 9)

    assert columns * width <= sheet.MAX_EDGE and rows * (height + sheet.LANE_HEIGHT) <= sheet.MAX_EDGE


def test_times_and_lags():
    assert [sheet.time_label(t) for t in (0, 9.96, 59.99, 75.25)] == ["0:00.0", "0:10.0", "1:00.0", "1:15.2"]
    onset = np.zeros(60)
    onset[5::10] = 1.0
    motion = np.roll(onset, 3)
    assert sheet.correlate(onset, motion) == (pytest.approx(1.0), 3)
    assert sheet.correlate(np.zeros(60), motion) == (0.0, 0)


@pytest.mark.parametrize("arguments", [{"columns": 0}, {"duration": 0.0}, {"start": -1.0}, {"bursts": ["9"]}], ids=str)
def test_bad_values_are_usage_errors(require_gpu, tmp_path, arguments):
    with pytest.raises(ObliqueError) as caught:
        contact_sheet(patch=GENERATIVE, out_dir=str(tmp_path), **{"duration": 0.5, **SMALL, **arguments})
    assert caught.value.code == "USAGE_ERROR"
