"""The click track: the flash lands on the first frame after every click.

``test:click120`` has a 1 ms click every 0.5 s. "The first frame after a click" is the first
frame whose time is at or past the end of the click. Everything expected here is worked out from
those click times, never from another render.

Analysis advances in hops of 256 samples (5.8 ms), and a click near the very end of a hop's
window is only picked up by the next one, so a frame less than about 11 ms after a click may not
see it yet. No frame at 30 or 60 fps falls there: the first one after a click is 17 ms or more
past its start. The single-frame times below stay clear of it too.
"""

from __future__ import annotations

import importlib
import math

import numpy as np
import pytest

SR = 44_100
GAP = 0.5  # seconds from one click to the next
LENGTH = (SR // 1000) / SR  # of a click
CLICKS = 20
ANALYSIS_LAG = 0.012  # at most this long from the start of a click to the hop that reports it
WIDTH, HEIGHT = 200, 20


def clicks_ended(t: float) -> list[float]:
    """Start times of the clicks that are over by *t*."""
    return [k * GAP for k in range(CLICKS) if k * GAP + LENGTH <= t + 1e-9]


def first_frames(fps: int) -> set[int]:
    """The first frame at or after the end of each click."""
    return {math.ceil((k * GAP + LENGTH) * fps) for k in range(CLICKS)}


@pytest.fixture
def renderer(gpu):
    # Imported late, so that no stubbed test can leave a fake behind in them.
    headless = importlib.import_module("oblique.core.headless_renderer")
    golden = importlib.import_module("oblique.testing.golden")
    with headless.HeadlessRenderer(golden.load_reference("ref_click"), WIDTH, HEIGHT) as renderer:
        yield renderer


def flash_of(pixels: np.ndarray) -> float:
    """Brightness of the field, which must be even."""
    field = pixels[: HEIGHT // 2, :, :3]
    assert field.min() == field.max()
    return float(field[0, 0, 0])


@pytest.mark.parametrize("fps", [30, 60])
def test_the_flash_is_on_the_first_frame_after_every_click(renderer, fps: int) -> None:
    times = [i / fps for i in range(round(CLICKS * GAP * fps))]

    levels = [flash_of(pixels) for pixels in renderer.iter_frames(times, fps)]

    expected = first_frames(fps)
    assert len(expected) == CLICKS and min(expected) == 1  # the click at time zero counts
    assert {i for i, level in enumerate(levels) if level > 0.999} == expected
    assert max(level for i, level in enumerate(levels) if i not in expected) <= 0.35


# Time of a single frame, and whether it is the first 30 fps frame after a click.
SINGLE_FRAMES = [
    (1 / 30, True),  # just after the click at time zero
    (2.0, False),  # a click starts now and has not been heard
    (3.517, True),  # between two frames of the 30 fps grid
    (4.2503, False),  # halfway between two clicks
    (5.02, True),
]


@pytest.mark.parametrize("t, lit", SINGLE_FRAMES)
def test_a_single_frame_sees_the_right_audio(renderer, t: float, lit: bool) -> None:
    heard = clicks_ended(t)
    since = t - heard[-1]
    # A single frame ends a run at 30 fps, so it flashes when a click ended within 1/30 s of it.
    assert lit == (since - LENGTH < 1 / 30)

    pixels = renderer.render_single(t)

    if lit:
        assert flash_of(pixels) == 1.0
    else:
        assert flash_of(pixels) <= 0.35
    # The bar is the time since the last click that was heard, as a share of the gap.
    bar = float((pixels[-1, :, 0] > 0.5).mean())
    pixel = 1 / WIDTH
    assert min((since - ANALYSIS_LAG) / GAP, 1) - pixel <= bar <= min(since / GAP, 1) + pixel
