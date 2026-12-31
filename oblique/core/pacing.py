"""Holding the live loop to the frame rate, and measuring how evenly frames reach the screen."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable, Sequence

# What a steady show keeps to, over any stretch of some seconds. Proposed, not yet agreed.
STEADY_RATE = 59 / 60  # of the frame rate asked for, at least
STEADY_P99 = 1.5  # frame periods between two frames, the 99th percentile stays under it

INTERVAL_WINDOW = 600  # intervals the percentiles look back over
_VSYNC_SHARE = 0.9  # of a frame period, waited when vsync paces the loop
_STEADY_HZ = 60  # a faster display may vary its refresh rate
_SPIN_SECONDS = 0.002  # the end of a wait is spun, as sleep() may overshoot


def is_steady(rate: float, p99_ms: float, fps: float) -> bool:
    """Whether a stretch of *rate* frames a second, with that p99 between two of them, is steady at *fps*."""
    return rate >= STEADY_RATE * fps and p99_ms < STEADY_P99 * 1000.0 / fps


def rate_and_p99(intervals: Sequence[float]) -> tuple[float, float]:
    """Frames a second and p99 (nearest rank) in milliseconds of *intervals* in seconds, zeros for none."""
    if not intervals:
        return 0.0, 0.0
    ordered = sorted(intervals)
    return len(ordered) / sum(ordered), ordered[math.ceil(0.99 * len(ordered)) - 1] * 1000.0


class FrameLimiter:
    """
    Keeps presented frames apart by the frame period of *fps*, with or without vsync.

    :meth:`present` waits and then swaps, so that the wait never delays the drawing of a frame.

    Without vsync it swaps on a schedule of exactly ``1 / fps``. A late frame goes out at once and
    the schedule restarts from it, with no burst of frames to catch up.

    With vsync the swap itself waits for the display, so the limiter only has to stay out of its
    way: it waits until 0.9 of a period after the previous swap returned, which is before the
    display refresh that ``fps`` asks for and, when ``fps`` is below the refresh rate, after the
    ones to be passed over (30 fps on a 60 Hz display takes every second refresh). Where the swap
    does not block, as for hidden windows on macOS and under Xvfb, this same wait bounds the
    loop, at about 1.1 times ``fps``. A ``fps`` above the refresh rate is capped by the display.

    A display that refreshes faster than 60 Hz varies its rate (ProMotion), so there is no steady
    refresh to wait for, and waiting from the last swap falls behind ``fps``. For a *refresh* above
    60 and above ``fps`` it keeps to the schedule, as without vsync.

    With vsync, 0.1 of a period is little room when a swap returns late, as that of a covered window
    does on macOS: GLFW sleeps to the next 1/60 s there, and sleeps too long. The wait then ends after
    the refresh it was meant for, and every such frame takes two. A swap that blocks so long after a
    wait shows it, and from then on the wait ends half a refresh early.

    ``waited``, ``overslept`` and ``swapped`` are the seconds that the last :meth:`present` took to wait,
    waited too long, and took to swap.
    """

    def __init__(
        self,
        fps: float,
        vsync: bool,
        now: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
        refresh: float = 0,
    ) -> None:
        self._from_swap = vsync and not refresh > max(_STEADY_HZ, fps)
        self._interval = (_VSYNC_SHARE if self._from_swap else 1.0) / fps
        self._period = 1.0 / fps
        self._refresh = 1.0 / refresh if refresh else self._period
        self._now = now
        self._sleep = sleep
        self.waited = self.overslept = self.swapped = 0.0
        self._last: float | None = None

    def present(self, swap: Callable[[], None]) -> None:
        """Wait until the next frame is due, then call *swap*."""
        came = now = self._now()
        due = now if self._last is None else max(self._last + self._interval, now)
        if due - now > _SPIN_SECONDS:
            self._sleep(due - now - _SPIN_SECONDS)
        while (now := self._now()) < due:
            pass
        swap()
        done = self._now()
        self.waited, self.overslept, self.swapped = due - came, now - due, done - now
        if self._from_swap:
            self._make_room(done)
        self._last = done if self._from_swap else due

    def _make_room(self, done: float) -> None:
        """End the next waits earlier if this one missed the refresh, or later again if swaps do not block."""
        missed = self._refresh / 2 + (1.0 - _VSYNC_SHARE) * self._period
        if self.waited > 0 and self.swapped > missed:
            self._interval = self._period - self._refresh / 2
        elif self._last is not None and done - self._last < 0.75 * self._period:
            self._interval = _VSYNC_SHARE * self._period


class FrameIntervals:
    """
    The times between presented frames.

    :attr:`dropped` counts, since the start, the intervals longer than 1.5 times *period*, the
    seconds a frame is expected to stay on screen. :attr:`last` is the newest interval in seconds.
    """

    def __init__(self, period: float) -> None:
        self.period = period
        self.count = 0
        self.dropped = 0
        self.last = 0.0
        self._recent: deque[float] = deque(maxlen=INTERVAL_WINDOW)
        self._last: float | None = None

    def presented(self, at: float) -> None:
        """Record that a frame reached the screen at *at* seconds."""
        if self._last is not None:
            interval = self.last = at - self._last
            self._recent.append(interval)
            self.count += 1
            if interval > 1.5 * self.period:
                self.dropped += 1
        self._last = at

    def percentiles_ms(self) -> tuple[float, float]:
        """p50 and p99 (nearest rank) of the last 600 intervals in milliseconds, zeros before any."""
        if not self._recent:
            return 0.0, 0.0
        ordered = sorted(self._recent)
        return tuple(ordered[math.ceil(share * len(ordered)) - 1] * 1000.0 for share in (0.5, 0.99))

    def summary(self) -> str:
        p50, p99 = self.percentiles_ms()
        return f"Frame pacing: {self.count} intervals, p50 {p50:.2f} ms, p99 {p99:.2f} ms, {self.dropped} dropped"
