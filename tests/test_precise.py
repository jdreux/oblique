"""The studies drawn pixel by pixel render, draw hard edges, follow their sound and do not flash."""

import importlib
from pathlib import Path

import numpy as np
import pytest

from oblique.core.headless_renderer import HeadlessRenderer
from oblique.toolkit.check import FLASHES_PER_SECOND, most_swings
from projects.precise import track
from tests.conftest import create_gpu_context

_STUDIES = {"ratio": "precise", "shift": "precise", "bits": "personal", "table": "personal"}


@pytest.fixture(scope="module")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("cache")


@pytest.fixture(autouse=True)
def own_sound(cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(cache))
    monkeypatch.delenv("PRECISE_TRACK", raising=False)
    monkeypatch.delenv("PRECISE_DEVICE", raising=False)
    create_gpu_context().release()


def frames(name: str, times: list[float], fps: int, width: int = 480, height: int = 270) -> list[np.ndarray]:
    patch = importlib.import_module(f"projects.{_STUDIES[name]}.{name}")
    with HeadlessRenderer(patch.oblique_patch, width, height) as renderer:
        return [frame[..., :3].copy() for frame in renderer.iter_frames(times, fps)]


@pytest.mark.parametrize("name", _STUDIES)
def test_it_moves_and_its_mean_brightness_does_not_flash(name: str) -> None:
    fps = 30
    start = 12 * track.BAR - 1.0  # the end of the rest and the densest bars
    seen = frames(name, [start + i / fps for i in range(4 * fps)], fps)

    assert np.isfinite(seen).all()
    assert 0.01 < seen[-1].mean() < 0.7
    assert np.abs(seen[-1] - seen[0]).max() > 0.9
    assert most_swings([float(frame.mean()) for frame in seen], fps) <= FLASHES_PER_SECOND


@pytest.mark.parametrize("name", ["bits", "ratio"])
@pytest.mark.parametrize("size", [(480, 270), (1920, 1080)])
def test_every_pixel_is_black_or_white(name: str, size: tuple[int, int]) -> None:
    picture = frames(name, [9.0 + i / 30 for i in range(4)], 30, *size)[-1]

    assert set(np.unique(picture)) == {0.0, 1.0}


def test_bits_is_black_in_silence_and_stands_still_in_a_short_gap() -> None:
    import soundfile as sf

    from oblique.inputs.audio.core.audio_file_input import AudioFileInput
    from projects.personal.bits import HOLD, Waveform

    path = Path(track.ensure_track()).with_name("tone.wav")
    s = np.arange(2 * track.SR) / track.SR
    sf.write(path, np.where(s < 0.5, 0.5 * np.sin(2 * np.pi * 220 * s), 0.0), track.SR)
    wave = Waveform(AudioFileInput(str(path)), 1920)

    def at(seconds: float) -> np.ndarray:
        wave.audio_input.advance_to(seconds)
        return wave.process().copy()

    playing, gap, later, silence = at(0.45), at(0.6), at(0.7), at(0.7 + HOLD)
    assert np.abs(playing).max() > 0.4
    assert np.array_equal(gap, later) and np.abs(gap).max() > 0.4
    assert not silence.any()


def test_table_shows_the_level_that_was_heard() -> None:
    from oblique import AudioFeatures, Score
    from projects.personal.table import BANDS, TableModule, TableParams

    score = Score(AudioFeatures(track.audio_input(), num_bands=BANDS))
    table = TableModule(TableParams(width=1920, height=1080, name="table", score=score))
    assert (table.levels == -1.0).all()

    # Read from the picture: the figures of one cell against a drawing of the same number
    figures = ["111101101101111", "010110010010111", "111001111100111", "111001111001111", "101101111001001"]
    figures += ["111100111001111", "111100111101111", "111001010010010", "111101111101111", "111101111001111"]
    picture = frames("table", [6.0 + i / 30 for i in range(16)], 30, 1920, 1080)[-1][..., 0]
    read = 0
    for row in range(77):
        for column in range(BANDS):
            cell = picture[row * 14 : row * 14 + 14, column * 20 : column * 20 + 20]
            if cell.max() < 0.2 or (cell[:, 0] > 0).all() or cell[2:12, 3:17].min() > 0:
                continue
            level = cell.max()
            text = []
            for x in (3, 11):
                dots = cell[2:12:2, x : x + 6 : 2]
                bits = "".join("1" if value > 0.5 * level else "0" for value in dots.ravel())
                if bits in figures:
                    text.append(figures.index(bits))
            read += len(text) == 2
    assert read > 10


def test_track_keeps_a_sixteenth_to_eight_frames() -> None:
    import soundfile as sf

    sound, rate = sf.read(track.ensure_track())
    assert track.STEP * 60 == pytest.approx(8.0)
    assert len(sound) / rate == pytest.approx(track.BARS * track.BAR, abs=0.01)
    assert 0.5 < np.abs(sound).max() < 1.0
