"""The frame being rendered: its number, time and seed, shared by everything that runs in it.

A frame loop wraps tick and render in :func:`begin_frame` and :func:`end_frame`. In between,
operators and modules can call :func:`current_frame`, and each of them runs once.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

Mode = Literal["live", "offline"]


@dataclass(frozen=True)
class FrameContext:
    index: int  # 0-based frame number since the loop started
    t: float  # patch time in seconds
    dt: float  # seconds since the previous frame (1 / fps offline)
    fps: float  # nominal frame rate
    audio_time: float  # audio is analysed up to this time, in seconds
    seed: int  # stable per run; rng(frame) derives from seed and index
    mode: Mode


@dataclass
class _OpenFrame:
    context: FrameContext
    at_end: list[Callable[[], None]] = field(default_factory=list)


_open: _OpenFrame | None = None
_serial = 0
_at_every_end: list[Callable[[], None]] = []


def begin_frame(ctx: FrameContext) -> None:
    """Open a frame. Only for frame loops, which must call :func:`end_frame` in a ``finally``.

    Raises ``RuntimeError`` and leaves the open frame alone if there is one: frames do not nest.
    """
    global _open, _serial
    if _open is not None:
        raise RuntimeError(f"Frame {_open.context.index} is still open. Call end_frame() before begin_frame().")
    _serial += 1
    _open = _OpenFrame(ctx)


def end_frame() -> None:
    """Close the frame, then run the work put off by :func:`run_at_frame_end` and :func:`at_every_frame_end`."""
    global _open
    if _open is None:
        raise RuntimeError("No frame is open. Call begin_frame() before end_frame().")
    callbacks = _open.at_end
    _open = None
    for callback in [*callbacks, *_at_every_end]:
        callback()


def at_every_frame_end(callback: Callable[[], None]) -> None:
    """Call *callback* at the end of every frame from now on."""
    _at_every_end.append(callback)


def current_frame() -> FrameContext:
    """Return the open frame. Raises ``RuntimeError`` outside a frame."""
    if _open is None:
        raise RuntimeError("No frame is open. current_frame() only works while a patch ticks or renders.")
    return _open.context


def frame_serial() -> int | None:
    """Return a number no other frame in this process has, or ``None`` outside a frame.

    Per-frame caches compare this, as two loops can both have a frame with the same index.
    """
    return None if _open is None else _serial


def run_at_frame_end(callback: Callable[[], None]) -> None:
    """Call *callback* once the open frame ends. Raises ``RuntimeError`` outside a frame."""
    if _open is None:
        raise RuntimeError("No frame is open, so there is no frame end to wait for.")
    _open.at_end.append(callback)


def unframed_context() -> FrameContext:
    """Return a stand-in frame for code that runs outside any frame loop, such as a unit test."""
    return FrameContext(index=0, t=0.0, dt=1.0 / 60.0, fps=60.0, audio_time=0.0, seed=0, mode="offline")


def rng(frame: FrameContext | None = None) -> np.random.Generator:
    """Return a generator seeded from the seed and index of *frame* (default: the open frame).

    Every call for one frame returns a new generator that yields the same numbers.
    """
    if frame is None:
        frame = current_frame()
    return np.random.default_rng((frame.seed % 2**64, frame.index))


def frame_count(duration: float, fps: float) -> int:
    """Frames in *duration* seconds at *fps*: the nearest whole number, and at least one."""
    return max(1, round(duration * fps))


def frame_times(start: float, count: int, fps: float) -> list[float]:
    """The times of *count* frames at *fps* from *start*."""
    return [start + i / fps for i in range(count)]


class FrameClock:
    """Numbers the frames of one loop and measures the time between them."""

    def __init__(self, fps: float, mode: Mode, seed: int = 0) -> None:
        self.fps = float(fps)
        self.mode: Mode = mode
        self.seed = seed
        self._next_index = 0
        self._last_t: float | None = None

    def advance(self, t: float, audio_time: float) -> FrameContext:
        """Return the context of the next frame, at patch time *t*.

        ``dt`` is ``1 / fps`` on the first frame, and 0 when *t* jumps backwards.
        """
        dt = 1.0 / self.fps if self._last_t is None else max(0.0, t - self._last_t)
        index = self._next_index
        self._next_index += 1
        self._last_t = t
        return FrameContext(
            index=index, t=t, dt=dt, fps=self.fps, audio_time=audio_time, seed=self.seed, mode=self.mode
        )
