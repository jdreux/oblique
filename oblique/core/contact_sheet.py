"""Frames of a patch across a piece of music, laid out as one image for a vision model to read.

:func:`sample_run` renders a span and keeps what a sheet needs. :func:`draw_row`,
:func:`draw_lane` and :func:`stack` draw it, so that other sheets can lay out rows their own way.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from oblique.core.errors import ObliqueError
from oblique.core.frame import frame_count, frame_times
from oblique.core.frame_analysis import analyze_temporal

if TYPE_CHECKING:
    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

MAX_EDGE = 1568  # vision models read an image up to this long without shrinking it
LANE_HEIGHT = 24
BURST_FRAMES = 8
KICKS_OR_EVEN = "kicks-or-even"
BURST_CELL_WIDTH = 192  # a strip of 8 is as wide as a default sheet
MAX_LAG = 4  # frames by which the picture may trail the sound
MOTION_SIZE = (64, 36)  # frames are compared at this size
_MIN_CELL_WIDTH = 32

BACKGROUND = (14, 14, 16)
BORDER_COLOUR = (60, 60, 68)
ENVELOPE_COLOUR = (110, 120, 135)
KICK_COLOUR = (255, 90, 60)
MARK_COLOUR = (255, 255, 255)
_MARK_HEIGHT = 6  # the cell markers hang from the top of a lane
_KICK_TOP = 10  # the kick ticks run from here to the bottom


@dataclass
class AudioTrack:
    """What was heard at each frame of a span."""

    onset: np.ndarray  # rise of AudioFeatures.energy since the frame before
    kicks: list[float]  # times of the kicks in the span
    peak: float  # loudest sample of the span, to scale every lane alike
    audio: BaseAudioInput

    def rms(self, start: float, end: float, columns: int) -> np.ndarray:
        """The RMS of each of *columns* equal parts of ``start`` to ``end``, 0 to 1 of the peak."""
        samples = _mono(self.audio, start, end)
        if not samples.size or not self.peak:
            return np.zeros(columns)
        edges = np.linspace(0, samples.size, columns + 1).astype(int)
        levels = [np.sqrt(np.mean(samples[a:b] ** 2)) if b > a else 0.0 for a, b in zip(edges, edges[1:])]
        return np.clip(np.asarray(levels) / self.peak, 0.0, 1.0)


@dataclass
class SheetRun:
    """A rendered span."""

    start: float
    duration: float
    cell_times: list[float]
    cells: list[np.ndarray]  # the frame nearest each cell time, ``(H, W, 4)``
    bursts: list[tuple[list[float], list[np.ndarray]]]  # times and frames of each burst
    small: list[np.ndarray]  # every frame of the span at MOTION_SIZE, ``(36, 64, 3)``
    motion: list[float]  # change of each frame of the span since the one before it
    temporal: dict[str, Any]  # analyze_temporal over the span at MOTION_SIZE, without the profile
    track: AudioTrack | None  # None for a patch without audio

    @property
    def reactivity(self) -> dict[str, Any]:
        """How closely the motion follows the audio. 0 for a patch without audio."""
        onset = self.track.onset if self.track else np.zeros(len(self.motion))
        correlation, lag = correlate(onset, np.asarray(self.motion))
        kicks = self.track.kicks if self.track else []
        return {"correlation": correlation, "lag_frames": lag, "kicks": kicks}


# -- measuring --------------------------------------------------------------


def default_duration(renderer: HeadlessRenderer, start: float) -> float:
    """The audio from *start* on, at most 60 seconds, or 8 seconds without audio."""
    audio = renderer.patch.audio_output
    length = None if audio is None or audio.is_live else getattr(audio.source, "length", None)
    if length is None:
        return 8.0
    left = length / audio.timeline.samplerate - start
    if left <= 0:
        raise ObliqueError("USAGE_ERROR", f"start={start:g} is past the end of the audio.", "Lower --start.")
    return min(60.0, left)


def cell_times(start: float, duration: float, count: int) -> list[float]:
    """*count* evenly spaced times in the span, the first at *start*."""
    return [start + i * duration / count for i in range(count)]


def analyse_audio(audio: BaseAudioInput, times: Sequence[float], end: float) -> AudioTrack:
    """Listen to *audio* at *times*, the frames of a span that ends at *end*.

    This moves the audio's head, so do it before rendering.
    """
    from oblique.processing.audio_features import AudioFeatures

    features = AudioFeatures(audio)
    energy: list[float] = []
    kicks: set[float] = set()
    for t in [*times, end]:
        audio.advance_to(t)
        energy.append(features.energy)
        kicks.update(kick for kick in features.kick_times if times[0] <= kick < end)
    onset = np.maximum(np.diff(energy[:-1], prepend=energy[0]), 0.0)
    samples = _mono(audio, times[0], end)
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    return AudioTrack(onset, sorted(kicks), peak, audio)


def correlate(onset: np.ndarray, motion: np.ndarray, max_lag: int = MAX_LAG) -> tuple[float, int]:
    """The highest Pearson correlation of *motion* with *onset* some frames earlier, and that lag."""
    best = None
    for lag in range(max_lag + 1):
        # The first frame has no frame before it, so its motion is not a measurement.
        heard, seen = onset[1 : len(onset) - lag], motion[1 + lag :]
        if len(seen) < 3 or heard.std() < 1e-9 or seen.std() < 1e-9:
            continue
        value = float(np.corrcoef(heard, seen)[0, 1])
        if best is None or value > best[0]:
            best = (value, lag)
    return best or (0.0, 0)


def _mono(audio: BaseAudioInput, start: float, end: float) -> np.ndarray:
    timeline = audio.timeline
    first, stop = (round(t * timeline.samplerate) for t in (start, end))
    return timeline.slice(first, stop).astype(np.float64).mean(axis=1)


def burst_starts(bursts: Sequence[str], start: float, duration: float, kicks: Sequence[float]) -> list[float]:
    """The times that *bursts* asks for: seconds, or ``kicks`` for a kick after 25% and after 60%.

    ``kicks-or-even`` is the same, with those two moments themselves where no kick follows.
    """
    times: list[float] = []
    for entry in bursts:
        if entry in ("kicks", KICKS_OR_EVEN):
            for share in (0.25, 0.6):
                even = start + share * duration if entry == KICKS_OR_EVEN else None
                found = next((kick for kick in kicks if kick > start + share * duration), even)
                if found is not None and found not in times:
                    times.append(found)
            continue
        try:
            t = float(entry)
        except ValueError:
            t = math.nan
        if not start <= t < start + duration:
            raise ObliqueError(
                "USAGE_ERROR",
                f"A burst must be 'kicks' or a time from {start:g} to {start + duration:g} s, got '{entry}'.",
            )
        times.append(t)
    return times


def sample_run(
    renderer: HeadlessRenderer,
    *,
    start: float,
    duration: float,
    fps: int,
    count: int,
    bursts: Sequence[str] = (),
    warmup: float = 2.0,
    observe: Callable[[float, np.ndarray], None] | None = None,
) -> SheetRun:
    """Render the span in order at *fps* and keep *count* cell frames, bursts and measurements.

    Up to *warmup* seconds before *start* are rendered first, unmeasured. *observe* is called with the
    time and pixels of every frame of the span.
    """
    length = max(1, frame_count(duration, fps))
    times = frame_times(start, length, fps)
    audio = renderer.patch.audio_output
    track = None
    if audio is not None and not audio.is_live:  # a live device is refused by the render below
        track = analyse_audio(audio, times, start + duration)

    cells_at = cell_times(start, duration, count)
    cell_frames = [min(length - 1, max(0, round((t - start) * fps))) for t in cells_at]
    firsts = [
        max(0, math.ceil((t - start) * fps - 1e-6))
        for t in burst_starts(bursts, start, duration, track.kicks if track else [])
    ]

    lead = math.floor(max(0.0, min(warmup, start)) * fps + 1e-9)
    total = max([length, *(first + BURST_FRAMES for first in firsts)])
    wanted = set(cell_frames).union(*(range(first, first + BURST_FRAMES) for first in firsts))
    kept: dict[int, np.ndarray] = {}
    small: list[np.ndarray] = []
    rendered = renderer.iter_frames(frame_times(start - lead / fps, lead + total, fps), fps)
    for index, frame in enumerate(rendered, start=-lead):
        if index in wanted:
            kept[index] = frame
        if 0 <= index < length:
            small.append(_shrink(frame))
            if observe is not None:
                observe(times[index], frame)

    motion = [0.0, *(_change(a, b) for a, b in zip(small, small[1:]))]
    temporal = analyze_temporal(small)
    temporal.pop("motion_profile")  # a number per frame is too much to read
    return SheetRun(
        start=start,
        duration=duration,
        cell_times=cells_at,
        cells=[kept[i] for i in cell_frames],
        bursts=[
            (
                frame_times(start + first / fps, BURST_FRAMES, fps),
                [kept[i] for i in range(first, first + BURST_FRAMES)],
            )
            for first in firsts
        ],
        small=small,
        motion=motion,
        temporal=temporal,
        track=track,
    )


def _shrink(frame: np.ndarray) -> np.ndarray:
    """*frame* at MOTION_SIZE, as ``(36, 64, 3)`` floats."""
    image = Image.fromarray(_bytes(frame)).resize(MOTION_SIZE, Image.Resampling.BOX)
    return np.asarray(image, dtype=np.float32) / 255.0


def _change(before: np.ndarray, after: np.ndarray) -> float:
    """Mean absolute difference of the luminance of two small frames."""
    weights = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    return float(np.abs((after - before) @ weights).mean())


# -- drawing ----------------------------------------------------------------


def fit_cell(columns: int, rows: int, cell_width: int, aspect: float) -> tuple[int, int]:
    """Cell width and height, made smaller if needed so the sheet's long edge is at most MAX_EDGE."""
    if columns < 1 or rows < 1 or cell_width < _MIN_CELL_WIDTH:
        raise ObliqueError(
            "USAGE_ERROR", f"A sheet needs at least 1 column, 1 row and cells {_MIN_CELL_WIDTH} pixels wide."
        )
    width = min(cell_width, MAX_EDGE // columns)
    tallest = MAX_EDGE // rows - LANE_HEIGHT
    if round(width / aspect) > tallest:
        width = math.floor(tallest * aspect)
    if width < _MIN_CELL_WIDTH:
        raise ObliqueError("USAGE_ERROR", f"{columns}x{rows} cells do not fit on a sheet.", "Ask for fewer cells.")
    return width, max(1, round(width / aspect))


def time_label(t: float, decimals: int = 1) -> str:
    """*t* seconds as ``m:ss.s``."""
    scale = 10**decimals
    minutes, rest = divmod(round(t * scale), 60 * scale)
    return f"{minutes}:{rest / scale:0{decimals + 3}.{decimals}f}"


def draw_cell(frame: np.ndarray, size: tuple[int, int], label: str) -> Image.Image:
    """*frame* at *size* with *label* on a dark backing in the top-left corner."""
    cell = Image.fromarray(_bytes(frame)).resize(size, Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(cell)
    draw.line((0, size[1] - 1, 0, 0, size[0] - 1, 0), fill=BORDER_COLOUR)  # parts dark frames
    font = ImageFont.load_default()
    box = draw.textbbox((4, 2), label, font=font)
    draw.rectangle((0, 0, box[2] + 3, box[3] + 2), fill=(0, 0, 0))
    draw.text((4, 2), label, font=font, fill=(255, 255, 255))
    return cell


def draw_row(frames: Sequence[np.ndarray], labels: Sequence[str], size: tuple[int, int], columns: int) -> Image.Image:
    """Cells of *size* side by side, on a strip *columns* cells wide."""
    row = Image.new("RGB", (columns * size[0], size[1]), BACKGROUND)
    for i, (frame, label) in enumerate(zip(frames, labels)):
        row.paste(draw_cell(frame, size, label), (i * size[0], 0))
    return row


def draw_lane(width: int, start: float, end: float, track: AudioTrack | None, marks: Sequence[float]) -> Image.Image:
    """The audio from *start* to *end*: its envelope, a tick per kick and a marker per time in *marks*."""
    lane = Image.new("RGB", (width, LANE_HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(lane)

    def column(t: float) -> int:
        return min(width - 2, max(0, int((t - start) / (end - start) * width)))

    if track is not None:
        for x, level in enumerate(track.rms(start, end, width)):
            height = round(level * (LANE_HEIGHT - 1))
            if height:
                draw.line((x, LANE_HEIGHT - 1, x, LANE_HEIGHT - 1 - height), fill=ENVELOPE_COLOUR)
    for t in marks:
        x = column(t)
        draw.polygon([(x - 3, 0), (x + 3, 0), (x, _MARK_HEIGHT - 1)], fill=MARK_COLOUR)
    for t in track.kicks if track else []:
        if start <= t < end:
            x = column(t)
            draw.rectangle((x, _KICK_TOP, x + 1, LANE_HEIGHT - 1), fill=KICK_COLOUR)
    return lane


def draw_sheet(run: SheetRun, size: tuple[int, int], columns: int, rows: int, label: str = "") -> Image.Image:
    """The cells of *run* in reading order, with the audio under each row. *label* leads the first cell's."""
    strips = []
    for row in range(rows):
        cells = slice(row * columns, (row + 1) * columns)
        times = run.cell_times[cells]
        end = run.start + (row + 1) * run.duration / rows
        labels = [time_label(t) for t in times]
        if label and row == 0:
            labels[0] = f"{label} {labels[0]}"
        strips.append(draw_row(run.cells[cells], labels, size, columns))
        strips.append(draw_lane(columns * size[0], times[0], end, run.track, times))
    return stack(strips)


def stack(strips: Sequence[Image.Image]) -> Image.Image:
    """*strips* one under another."""
    sheet = Image.new("RGB", (max(s.width for s in strips), sum(s.height for s in strips)), BACKGROUND)
    top = 0
    for strip in strips:
        sheet.paste(strip, (0, top))
        top += strip.height
    return sheet


def _bytes(frame: np.ndarray) -> np.ndarray:
    return (np.clip(frame[:, :, :3], 0.0, 1.0) * 255).astype(np.uint8)
