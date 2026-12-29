"""The hard checks of ``oblique critique``, each on frames made for it."""

import numpy as np
import pytest

from oblique.core import look

FPS = 30


def flat(level: float | tuple[float, float, float], size: tuple[int, int] = (36, 64)) -> np.ndarray:
    frame = np.ones((*size, 4), dtype=np.float32)
    frame[:, :, :3] = level
    return frame


def with_area(share: float, inside: float, outside: float) -> np.ndarray:
    """*share* of the pixels at *inside*, the rest at *outside*."""
    frame = flat(outside, (100, 100))
    frame[: round(100 * share), :, :3] = inside
    return frame


def meter(frames: list[np.ndarray]) -> look.LookMeter:
    found = look.LookMeter(FPS)
    for index, frame in enumerate(frames):
        found.add(index / FPS, frame)
    return found


def hues(degrees: list[int]) -> np.ndarray:
    """A frame with a stripe of fully saturated colour for each hue."""
    frame = flat(0.0)
    for column, stripe in enumerate(np.array_split(np.arange(64), len(degrees))):
        sector = degrees[column] / 60
        rgb = [np.clip(abs((sector - shift) % 6 - 3) - 1, 0, 1) for shift in (0, 2, 4)]
        frame[:, stripe, :3] = rgb
    return frame


@pytest.mark.parametrize(
    ("dark", "level", "status", "value"),
    [(5, 0.0, "pass", 0.5), (4, 0.0, "fail", 0.4), (10, 0.019, "pass", 1.0), (10, 0.021, "fail", 0.0)],
)
def test_true_black_needs_a_little_black_in_half_of_the_frames(dark, level, status, value):
    check = meter([with_area(0.02, level, 0.5)] * dark + [flat(0.5)] * (10 - dark)).true_black()

    assert (check.code, check.status, check.value) == ("TRUE_BLACK", status, value)


def test_true_black_is_measured_on_the_shown_values_and_not_on_linear_light():
    # 0.1 as shown is 0.01 in linear light, which would count as black.
    assert meter([flat(0.1)]).true_black().status == "fail"


def test_one_frame_with_too_much_clipping_fails():
    fine, over = with_area(0.04, 1.0, 0.2), with_area(0.05, 1.0, 0.2)

    assert meter([fine] * 9).highlight_clip().status == "pass"
    check = meter([*[fine] * 9, over]).highlight_clip()
    assert (check.code, check.status, check.value) == ("HIGHLIGHT_CLIP", "fail", 0.05)


@pytest.mark.parametrize(
    ("degrees", "families"),
    [
        ([0], 1),
        ([345, 15], 1),  # one family across the end of the circle
        ([10, 30, 50], 1),
        ([0, 120, 240], 3),
        ([0, 90, 180, 270], 4),
        (list(range(0, 360, 10)), 6),  # a rainbow has no gaps, and is still not one family
    ],
    ids=str,
)
def test_hue_families(degrees, families):
    check = meter([hues(degrees)]).hue_families()

    assert (check.code, check.value) == ("HUE_FAMILIES", families)
    assert check.status == ("pass" if families <= 3 else "fail")


def test_colours_of_the_whole_span_count_together():
    frames = [hues([degrees]) for degrees in (0, 90, 180, 270) for _ in range(FPS)]

    assert meter(frames).hue_families().value == 4


def test_grey_near_black_and_a_few_stray_pixels_have_no_hue():
    stray = flat(0.5)
    stray[0, 0, :3] = (0.0, 1.0, 0.0)

    for frame in (flat(0.5), flat((0.1, 0.0, 0.0)), stray):
        check = meter([frame]).hue_families()
        assert (check.status, check.value) == ("pass", 0)
    mostly_red = hues([0] * 60 + [120] * 1 + [240] * 1)
    assert meter([mostly_red]).hue_families().value == 1


@pytest.mark.parametrize(("swings", "status"), [(3, "pass"), (4, "fail")])
def test_flash_rate(swings, status):
    check = look.flash_rate(swings, 3, 0.2)
    assert (check.code, check.status, check.value) == ("FLASH_RATE", status, swings)


@pytest.mark.parametrize(("correlation", "status"), [(0.25, "pass"), (0.24, "fail"), (-0.5, "fail")])
def test_audio_link(correlation, status):
    check = look.audio_link({"correlation": correlation}, heard=True)
    assert (check.code, check.status, check.value) == ("AUDIO_LINK", status, correlation)


def test_a_patch_without_audio_is_not_judged_on_it():
    for check in (look.audio_link({"correlation": 0.0}, heard=False), look.section_contrast(None)):
        assert (check.status, check.value) == ("not_applicable", None)


def test_section_contrast_compares_the_groove_with_the_breakdown():
    left, right = flat(0.0), flat(0.0)
    left[:, :32, :3] = right[:, 32:, :3] = 1.0

    def contrast(breakdown: np.ndarray) -> look.HardCheck:
        sections = look.SectionHashes(FPS)
        for t in look.section_times(FPS):
            # The crossfade between the two must not count.
            between = look.GROOVE[1] < t < look.BREAKDOWN[0]
            sections.add(t, flat(0.5) if between else left if t <= look.GROOVE[1] else breakdown)
        assert (len(sections.groove), len(sections.breakdown)) == (13, 6)
        return look.section_contrast(sections)

    assert (contrast(left).status, contrast(left).value) == ("fail", 0)
    assert (contrast(right).status, contrast(right).value) == ("pass", 64)


@pytest.mark.parametrize(("still", "status"), [(0.25, "pass"), (0.5, "fail")])
def test_dead_area_is_a_share_of_what_is_lit(still, status):
    # The top half is always black. Of the lower half, *still* never changes.
    frames = []
    for level in (0.2, 0.6, 0.9):
        frame = np.zeros((40, 64, 3), dtype=np.float32)
        frame[20:] = level
        frame[20 : 20 + round(20 * still)] = 0.5
        frames.append(frame)
    check = look.dead_area(frames)

    assert (check.code, check.status, check.value) == ("DEAD_AREA", status, still)


def test_a_change_of_hue_alone_is_a_change_and_faint_grain_is_not():
    # Red and blue levels with the same luminance.
    coloured = [np.full((36, 64, 3), rgb, dtype=np.float32) for rgb in ((0.3, 0.0, 0.0), (0.0, 0.0, 0.883))]
    rng = np.random.default_rng(1)
    grain = [np.float32(0.5 + rng.uniform(-0.005, 0.005, (36, 64, 3))) for _ in range(10)]

    assert look.dead_area(coloured).value == 0
    assert look.dead_area(grain).value == 1
    assert look.dead_area([np.zeros((36, 64, 3), dtype=np.float32)] * 3).status == "not_applicable"
