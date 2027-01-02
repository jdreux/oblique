"""Numeric checks of how a patch looks: is there black, does it clip, how many colours, does it follow the music.

Every value is measured on the frames as they are shown: display-encoded numbers from 0 to 1, never
converted to linear light, with the same luminance weights as :mod:`oblique.core.frame_analysis`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from oblique.core.frame_analysis import _hue_saturation, _luminance, hash_distance, perceptual_hash

BLACK = 0.02  # luminance under which a pixel is black: 5 of 255
CLIPPED = 0.99  # luminance over which a pixel is clipped, as in analyze_frame
BLACK_AREA = 0.02
BLACK_FRAMES = 0.5
CLIPPED_AREA = 0.05
MAX_HUE_FAMILIES = 3
AUDIO_CORRELATION = 0.25
SECTION_DISTANCE = 12  # of the 64 bits of a perceptual hash
DEAD_SHARE = 0.3

# A hue counts when it can be seen: noise in near-black pixels has a hue too.
_MIN_SATURATION = 0.3
_MIN_VALUE = 0.15
_MIN_COLOURED = 0.005  # share of all pixels; with fewer the picture is monochrome
_HUE_BINS = 72  # of 5 degrees
_FAMILY_BINS = 12  # a hue family spans 60 degrees
_COVERED = 0.95  # the rest of the saturated pixels are strays
_CHANGE = 0.02  # a smaller change of a channel is noise

# The first groove and the breakdown of test:groove, clear of the crossfades between them.
GROOVE = (10.0, 22.0)
BREAKDOWN = (25.0, 30.0)

Status = Literal["pass", "fail", "not_applicable"]


@dataclass
class HardCheck:
    code: str
    status: Status
    value: float | None  # None when the check does not apply
    rule: str  # what the value must be to pass
    detail: str  # what the value is


def _check(code: str, passed: bool, value: float, rule: str, detail: str) -> HardCheck:
    return HardCheck(code, "pass" if passed else "fail", round(value, 4), rule, detail)


def _skip(code: str, rule: str, why: str) -> HardCheck:
    return HardCheck(code, "not_applicable", None, rule, why)


class SectionHashes:
    """Hashes of one frame a second from the groove and the breakdown of ``test:groove``."""

    def __init__(self, fps: int) -> None:
        self.fps = fps
        self.groove: list[str] = []
        self.breakdown: list[str] = []

    def add(self, t: float, frame: np.ndarray) -> None:
        if round(t * self.fps) % self.fps:
            return
        for (start, end), hashes in ((GROOVE, self.groove), (BREAKDOWN, self.breakdown)):
            if start <= t <= end:
                hashes.append(perceptual_hash(frame))


class LookMeter:
    """Takes in every frame of a span, in order, and keeps the numbers that the checks need."""

    def __init__(self, fps: int) -> None:
        self.sections = SectionHashes(fps)
        self.black: list[float] = []  # share of black pixels of each frame
        self.clipped: list[float] = []
        self.brightness: list[float] = []
        self._hues = np.zeros(_HUE_BINS)
        self._pixels = 0
        self._hue_every = max(1, fps // 2)

    def add(self, t: float, frame: np.ndarray) -> None:
        rgb = np.clip(frame[:, :, :3], 0.0, 1.0)
        luminance = _luminance(rgb)
        if len(self.brightness) % self._hue_every == 0:
            self._add_hues(rgb)
        self.black.append(float((luminance < BLACK).mean()))
        self.clipped.append(float((luminance > CLIPPED).mean()))
        self.brightness.append(float(luminance.mean()))
        self.sections.add(t, frame)

    def _add_hues(self, rgb: np.ndarray) -> None:
        hue, saturation = _hue_saturation(rgb)
        seen = hue[(saturation >= _MIN_SATURATION) & (rgb.max(axis=2) >= _MIN_VALUE)]
        self._hues += np.histogram(seen, bins=_HUE_BINS, range=(0.0, 1.0))[0]
        self._pixels += hue.size

    def true_black(self) -> HardCheck:
        share = float(np.mean(np.asarray(self.black) >= BLACK_AREA))
        return _check(
            "TRUE_BLACK",
            share >= BLACK_FRAMES,
            share,
            f"at least {BLACK_FRAMES}",
            f"share of frames with {BLACK_AREA:.0%} or more of the pixels under {BLACK} luminance",
        )

    def highlight_clip(self) -> HardCheck:
        worst = max(self.clipped)
        detail = f"share of clipped pixels (luminance over {CLIPPED}) in the worst frame"
        return _check("HIGHLIGHT_CLIP", worst < CLIPPED_AREA, worst, f"under {CLIPPED_AREA}", detail)

    def hue_families(self) -> HardCheck:
        rule = f"at most {MAX_HUE_FAMILIES}"
        if self._hues.sum() < _MIN_COLOURED * self._pixels:
            return _check("HUE_FAMILIES", True, 0, rule, "hue families; the picture is monochrome")
        centres = hue_families(self._hues)
        detail = f"hue families, 60 degrees wide, around {', '.join(f'{centre} degrees' for centre in centres)}"
        return _check("HUE_FAMILIES", len(centres) <= MAX_HUE_FAMILIES, len(centres), rule, detail)


def hue_families(histogram: np.ndarray) -> list[int]:
    """The centres in degrees of the 60-degree arcs, largest first, that hold 95% of a circular *histogram*."""
    left = histogram.astype(float)
    stray = (1.0 - _COVERED) * left.sum()
    centres = []
    while left.sum() > stray:
        arcs = np.convolve(np.concatenate([left, left[: _FAMILY_BINS - 1]]), np.ones(_FAMILY_BINS), "valid")
        first = int(np.argmax(arcs))
        members = (first + np.arange(_FAMILY_BINS)) % _HUE_BINS
        # The centre of what the arc holds, not of the arc, which may be mostly empty.
        middle = first + 0.5 + float(np.average(np.arange(_FAMILY_BINS), weights=left[members]))
        centres.append(round(middle * 360 / _HUE_BINS) % 360)
        left[members] = 0.0
    return centres


def audio_link(reactivity: dict[str, Any], heard: bool) -> HardCheck:
    """*heard* is whether the patch has audio with something in it to follow."""
    rule = f"at least {AUDIO_CORRELATION}"
    if not heard:
        return _skip("AUDIO_LINK", rule, "the patch has no audio, or nothing in it rises")
    value = reactivity["correlation"]
    detail = "correlation of the motion with the rises of the audio's energy"
    return _check("AUDIO_LINK", value >= AUDIO_CORRELATION, value, rule, detail)


def section_contrast(sections: SectionHashes | None) -> HardCheck:
    """*sections* is ``None`` for a patch that has no audio."""
    rule = f"at least {SECTION_DISTANCE}"
    if sections is None:
        return _skip("SECTION_CONTRAST", rule, "the patch has no audio, so it has no sections")
    distances = [hash_distance(a, b) for a in sections.groove for b in sections.breakdown]
    value = sum(distances) / len(distances)
    detail = "mean hash distance, of 64, between frames of the groove and of the breakdown of test:groove"
    return _check("SECTION_CONTRAST", value >= SECTION_DISTANCE, value, rule, detail)


def dead_area(small: Sequence[np.ndarray]) -> HardCheck:
    """*small* is every frame of the span, shrunk to ``contact_sheet.MOTION_SIZE`` so that grain averages out."""
    rule = f"under {DEAD_SHARE}"
    stacked = np.stack(small)
    low, high = stacked.min(axis=0), stacked.max(axis=0)
    lit = _luminance(high) >= BLACK
    if not lit.any():
        return _skip("DEAD_AREA", rule, "the picture is black")
    still = (high - low).max(axis=2) < _CHANGE
    detail = "share of the area that is ever lit, on a 64x36 grid, that never changes"
    value = float((still & lit).sum() / lit.sum())
    return _check("DEAD_AREA", value < DEAD_SHARE, value, rule, detail)


def flash_rate(swings: int, limit: int, size: float) -> HardCheck:
    detail = f"swings of the mean brightness by over {size} within one second, the most in the span"
    return _check("FLASH_RATE", swings <= limit, swings, f"at most {limit}", detail)


def section_times(fps: int) -> list[float]:
    """The frames to render to see both sections, with two seconds of run-up."""
    first, last = math.floor((GROOVE[0] - 2.0) * fps), math.ceil(BREAKDOWN[1] * fps)
    return [index / fps for index in range(first, last + 1)]
