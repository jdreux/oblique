"""Holding the live loop to the frame rate, and measuring how evenly frames reach the screen."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable

INTERVAL_WINDOW = 600  # intervals the percentiles look back over
_VSYNC_SHARE = 0.9  # of a frame period, waited when vsync paces the loop
_STEADY_HZ = 60  # a faster display may vary its refresh rate
_SPIN_SECONDS = 0.002  # the end of a wait is spun, as sleep() may overshoot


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
        self._now = now
        self._sleep = sleep
        self._last: float | None = None

    def present(self, swap: Callable[[], None]) -> None:
        """Wait until the next frame is due, then call *swap*."""
        now = self._now()
        due = now if self._last is None else max(self._last + self._interval, now)
        if due - now > _SPIN_SECONDS:
            self._sleep(due - now - _SPIN_SECONDS)
        while self._now() < due:
            pass
        swap()
        self._last = self._now() if self._from_swap else due


class FrameIntervals:
    """
    The times between presented frames.

    :attr:`dropped` counts, since the start, the intervals longer than 1.5 times *period*, the
    seconds a frame is expected to stay on screen.
    """

    def __init__(self, period: float) -> None:
        self.period = period
        self.count = 0
        self.dropped = 0
        self._recent: deque[float] = deque(maxlen=INTERVAL_WINDOW)
        self._last: float | None = None

    def presented(self, at: float) -> None:
        """Record that a frame reached the screen at *at* seconds."""
        if self._last is not None:
            interval = at - self._last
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
