"""Small helpers for movement in patches: soft ramps, slow breathing, and values that follow a target."""

from __future__ import annotations

import math

from oblique.core.frame import current_frame


def smooth(x: float) -> float:
    """0 to 1 with soft ends."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def ramp(t: float, start: float, end: float) -> float:
    """0 before *start*, 1 after *end*, with soft ends between."""
    return smooth((t - start) / (end - start))


def breath(period: float, offset: float = 0.0) -> float:
    """0 to 1 and back once in *period* seconds of patch time, starting *offset* of a round later."""
    return 0.5 - 0.5 * math.cos(2.0 * math.pi * (current_frame().t / period + offset))


class Ease:
    """A number that follows its target, with ``tau`` seconds to close most of the gap.

    Call :meth:`to` once per frame. Without *dt* it takes the frame's.
    """

    def __init__(self, value: float, tau: float) -> None:
        self.value, self.tau = value, tau

    def to(self, target: float, dt: float | None = None, tau: float | None = None) -> float:
        if dt is None:
            dt = min(max(current_frame().dt, 0.0), 0.1)
        self.value += (target - self.value) * (1.0 - math.exp(-dt / (tau or self.tau)))
        return self.value
