"""The blocks that turn sound and numbers into pictures, and pictures into bits, sums, figures and a readout."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from oblique import AudioFeatures, AudioFileInput, BaseAVModule, CompositeOp, ObliquePatch, Score
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.registry import discover_modules
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.waveform import WaveformModule, WaveformParams
from oblique.modules.core.units import frame_units
from oblique.modules.effects.bits import BitsModule
from oblique.modules.effects.figures import FiguresModule
from oblique.modules.effects.readout import ReadoutModule
from oblique.modules.generative.history import HistoryModule, HistoryParams
from oblique.modules.generative.ratio import RatioModule, RatioParams
from oblique.processing.waveform import Waveform
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar, lines
from tests.modules.test_blocks import Flat, disc
from tests.modules.test_library_audit import render

Build = Callable[[int, int], BaseAVModule]
LEVELS = [0.1, 0.9, 0.4, 0.6]


@pytest.fixture(autouse=True)
def require_gpu(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(tmp_path_factory.getbasetemp() / "number_blocks"))
    create_gpu_context().release()


def sound() -> AudioFileInput:
    return AudioFileInput(str(ensure_test_audio("groove")))


def waveform(w: int, h: int, **values) -> WaveformModule:
    return WaveformModule(WaveformParams(width=w, height=h, audio_input=sound(), **values))


def history(w: int, h: int, **values) -> HistoryModule:
    return HistoryModule(HistoryParams(width=w, height=h, **{"levels": LEVELS, **values}))


def ratio(w: int, h: int, **values) -> RatioModule:
    return RatioModule(RatioParams(width=w, height=h, **values))


def picture(build: Build, w: int = 1920, h: int = 1080, count: int = 1) -> np.ndarray:
    """Red of the last frame, with the first row at the top."""
    return render(build, w, h, count=count)[::-1, :, 0]


# -- the module bar -------------------------------------------------------------

_BAR: dict[str, Build] = {
    "WaveformModule": waveform,
    "HistoryModule": history,
    "RatioModule": ratio,
    "BitsModule": lambda w, h: lines(w, h).to(BitsModule, strips=6, depth=6),
    "FiguresModule": lambda w, h: disc(w, h, 0.3).to(FiguresModule),
    "ReadoutModule": lambda w, h: disc(w, h, 0.3).to(ReadoutModule, hits=1),
}


@pytest.mark.extended
@pytest.mark.parametrize("name", sorted(_BAR))
def test_module_bar(name: str) -> None:
    assert_module_bar(_BAR[name])


_PROBES: dict[str, Callable[[int, int, dict], BaseAVModule]] = {
    "WaveformModule": lambda w, h, v: waveform(w, h, **v),
    "HistoryModule": lambda w, h, v: history(w, h, **v),
    "RatioModule": lambda w, h, v: ratio(w, h, **v),
    "BitsModule": lambda w, h, v: waveform(w, h).to(BitsModule, **{"strips": 2, "depth": 6, **v}),
    "FiguresModule": lambda w, h, v: history(w, h, rate=60.0).to(FiguresModule, **v),
    "ReadoutModule": lambda w, h, v: disc(w, h, 0.3).to(ReadoutModule, **{"hits": 1, "find": "bright", **v}),
}
# Ends of a range that suit the probe better than its own
_ENDS = {
    "hits": (0, 1),
    "fraction": (1.0, 3.0),
    "offset": (1, 9),
    "cell": (20.0, 40.0),
    "gap": (0.0, 1.0),
    "share": (0.2, 0.6),
    "center": (0.0, 0.2),
    "place": (0.0, 0.2),
    "rate": (5.0, 60.0),
}
# A value that needs time or silence to show has a test of its own below
_ELSEWHERE = {("WaveformModule", "hold"), ("ReadoutModule", "rise")}


def _values() -> list[tuple[str, str]]:
    modules = discover_modules()
    found = [(n, p.name) for n in _PROBES for p in modules[n].params if p.min is not None and p.semantic != "texture"]
    return sorted(set(found) - _ELSEWHERE)


@pytest.mark.extended
@pytest.mark.parametrize(("name", "value"), _values())
def test_every_value_changes_the_picture(name: str, value: str) -> None:
    spec = next(p for p in discover_modules()[name].params if p.name == value)
    low, high = _ENDS.get(value, (spec.min, spec.max))
    if isinstance(spec.default, tuple):
        low, high = (low, 7.0 if value == "fraction" else low), (high, 7.0 if value == "fraction" else high)
    elif isinstance(spec.default, bool):
        low, high = bool(low), bool(high)
    elif isinstance(spec.default, int):
        low, high = int(low), int(high)
    a, b = (render(lambda w, h, v=v: _PROBES[name](w, h, {value: v}), 320, 180, count=12) for v in (low, high))
    assert np.abs(a - b).max() > 0.02, f"{name}.{value} has no effect"


# -- drawing by the pixel -------------------------------------------------------


@pytest.mark.parametrize(
    ("size", "units"),
    [
        ((1920, 1080), (1920, 1080)),
        ((3840, 2160), (1920, 1080)),
        ((960, 540), (1920, 1080)),
        ((480, 270), (1920, 1080)),
        ((1280, 720), (1280, 720)),
        ((1800, 1169), (1800, 1169)),
    ],
)
def test_a_unit_is_a_whole_number_of_pixels_or_a_whole_share_of_one(size, units) -> None:
    assert frame_units(*size) == units


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720), (1801, 1169)])
@pytest.mark.parametrize(
    "build",
    [
        lambda w, h: waveform(w, h).to(BitsModule, signed=True),
        lambda w, h: ratio(w, h),
        lambda w, h: disc(w, h, 0.3, glow=1.0).to(RatioModule, share=1.0),
        lambda w, h: disc(w, h, 0.3, glow=1.0).to(FiguresModule, depth=0.0),
        lambda w, h: ratio(w, h).mix(waveform(w, h).to(BitsModule), amount=1.0, op=CompositeOp.DIFFERENCE),
    ],
    ids=["bits", "ratio", "raster", "figures", "difference"],
)
def test_every_pixel_is_black_or_white(build: Build, size: tuple[int, int]) -> None:
    assert set(np.unique(picture(build, *size, count=12))) == {0.0, 1.0}


def test_a_4k_frame_is_the_same_with_twice_the_pixels() -> None:
    build = lambda w, h: disc(w, h, 0.3).to(FiguresModule)  # noqa: E731
    small, large = picture(build), picture(build, 3840, 2160)
    assert np.abs(large[::2, ::2] - small).mean() < 0.002
    assert (large[::2] == large[1::2]).all() and (large[:, ::2] == large[:, 1::2]).all()


# -- learnt from the studies ----------------------------------------------------


@pytest.mark.parametrize("name", ["bits", "ratio"])
def test_the_blocks_draw_the_study_they_were_learnt_from_to_the_pixel(name: str) -> None:
    import importlib

    from projects.precise.ratio import FRACTIONS
    from projects.precise.track import audio_input

    def rebuilt(w: int, h: int) -> ObliquePatch:
        audio = audio_input()
        if name == "bits":
            out = WaveformModule(WaveformParams(width=w, height=h, audio_input=audio)).to(BitsModule, signed=True)
        else:
            f = AudioFeatures(audio)
            score = Score(f)
            out = ratio(
                w,
                h,
                cell=(2, 90),
                gap=(0, 2),
                center=(-480 / 1080, 0.0),
                fraction=lambda: FRACTIONS[f.kick_count % 8] if score.drums else (0, 1),
                offset=lambda: 7 * (f.hat_count % 16 - 4),
            )
        return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)

    study = importlib.import_module(f"projects.{'personal' if name == 'bits' else 'precise'}.{name}").oblique_patch
    seen = []
    for build in (study, rebuilt):
        with HeadlessRenderer(build, 1920, 1080) as renderer:
            *_, last = renderer.iter_frames([12.4 + i / 15 for i in range(31)], 15)
            seen.append(last[..., :3].copy())
    assert seen[0].max() == 1.0
    assert np.array_equal(*seen)


# -- each block -----------------------------------------------------------------


def test_a_waveform_stands_in_a_gap_as_long_as_it_is_held(tmp_path: Path) -> None:
    rate = 44100
    s = np.arange(3 * rate) / rate
    sf.write(tmp_path / "tone.wav", np.where(s < 0.5, 0.5 * np.sin(2 * np.pi * 220 * s), 0.0), rate)
    audio = AudioFileInput(str(tmp_path / "tone.wav"))
    wave = Waveform(audio, 1920, hold=0.6)

    def at(seconds: float) -> np.ndarray:
        audio.advance_to(seconds)
        return wave.process().copy()

    tone = at(0.4)
    assert tone.shape == (1920, 2) and tone.max() == pytest.approx(0.5, abs=0.01)
    assert np.abs(at(0.45) - tone).max() < 0.05  # it stands still
    assert at(0.9).max() > 0.4 and np.array_equal(at(1.0), at(0.95))
    assert np.abs(at(1.5)).max() == 0.0


def test_history_writes_a_row_and_leaves_the_next_one_empty() -> None:
    table = render(lambda w, h: history(w, h, rate=30.0), 1920, 1080, count=4)[::-1, :, 0][7::14, 10::20]

    assert table.shape == (77, 96)
    np.testing.assert_allclose(table[:4], np.repeat(LEVELS, 24)[None].repeat(4, 0), atol=0.001)
    assert (table[4:] < 0.0).all()


def test_history_takes_a_changing_cell_and_an_empty_list() -> None:
    cells = iter([(20, 14)] * 3 + [(40, 28)] * 9)
    now = [(20, 14)]

    def cell() -> tuple[int, int]:
        now[0] = next(cells, now[0])
        return now[0]

    assert picture(lambda w, h: history(w, h, cell=cell), 320, 180, count=8).max() > 0.5
    assert picture(lambda w, h: history(w, h, levels=[]), 320, 180).max() <= 0.0


def test_figures_say_how_bright_the_picture_is() -> None:
    four, two = ["101", "101", "111", "001", "001"], ["111", "001", "111", "100", "111"]
    dots = np.array([[int(c) for c in a + "0" + b] for a, b in zip(four, two)])
    drawn = np.kron(dots, np.ones((2, 2)))

    def cell(level: float, **values) -> np.ndarray:
        return picture(lambda w, h: Flat(w, h, level).to(FiguresModule, depth=0.0, **values))[:14, :20]

    assert np.array_equal(cell(0.42)[2:12, 3:17], drawn)
    assert np.array_equal(cell(0.42, reverse=0.4)[2:12, 3:17], 1.0 - drawn)
    assert (cell(0.05) > 0.5).sum() == 4  # only a dot
    assert cell(-1.0).max() == 0.0


def test_ratio_prints_a_picture_as_bright_as_it_is() -> None:
    for level in (0.25, 0.75):
        printed = picture(
            lambda w, h, level=level: Flat(w, h, level).to(RatioModule, share=1.0, gap=(0, 0), offset=101)
        )
        assert printed.mean() == pytest.approx(level, abs=0.03)


def _spots(levels: list[list[float]]) -> Build:
    """A picture of four columns, whose numbers are those of the frame."""
    frame = iter(levels)
    now = [levels[0]]

    def numbers() -> list[float]:
        now[0] = next(frame, now[0])
        return now[0]

    return lambda w, h: history(w, h, levels=numbers, cell=(480, 1080), rate=0.0)


def _crossed(values: list[list[float]], hits: list[int], **options) -> int | None:
    """Which of the four columns has the hairlines after the last frame."""
    beat = iter(hits)
    now = [0]

    def count() -> int:
        now[0] = next(beat, now[0])
        return now[0]

    def build(w: int, h: int) -> BaseAVModule:
        black = Flat(w, h, 0.0)
        source = _spots(values)(w, h)
        return black.to(ReadoutModule, values_texture=source, hits=count, cell=(480, 1080), size=0, **options)

    seen = picture(build, count=len(values))[540]
    lit = np.flatnonzero(seen > 0.5)
    return None if not len(lit) else int(lit[-1] - 2) // 480  # the line at its right side


def test_a_readout_finds_what_just_lit_up_and_not_what_was_bright_before() -> None:
    values = [[0.9, 0.0, 0.0, 0.0]] * 3 + [[0.9, 0.0, 0.5, 0.2]] * 3
    hits = [0, 0, 0, 1, 1, 1]

    assert _crossed(values, hits) == 2
    assert _crossed(values, hits, find="bright") == 0
    assert _crossed(values, [0] * 6) is None
    assert _crossed(values, hits, show=False) is None


def test_a_readout_goes_on_looking_only_while_the_hit_rises() -> None:
    values = [[0.0] * 4, [0.0, 0.3, 0.0, 0.0], [0.0, 0.3, 0.6, 0.0], [0.0, 0.3, 0.6, 0.0]]
    hits = [0, 1, 1, 1]

    assert _crossed(values, hits, rise=0.1) == 2
    assert _crossed(values, hits, rise=0.0) == 1


def test_an_unknown_way_to_find_is_refused() -> None:
    with pytest.raises(Exception, match="find is 'loudest'"):
        picture(lambda w, h: Flat(w, h).to(ReadoutModule, find="loudest"), 320, 180)
