"""Reads the music as the pieces need it: hits with their age, drops and breaks, and slow clocks.

``AudioFeatures.groove`` turns on at the third kick. A picture that changes scene should turn on the
first, so :class:`Score` goes by the time since the last kick.
"""

from __future__ import annotations

import math

from oblique import AudioFeatures
from oblique.core.frame import current_frame

NEVER = 99.0  # age of a hit that has not happened
_OVERDUE = 0.75  # seconds without a kick after which the drums have stopped


def smooth(x: float) -> float:
    """0 to 1 with soft ends."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


class Score:
    """Call :meth:`update` once per frame, first thing in the tick.

    Attributes
    ----------
    f:
        The :class:`AudioFeatures` behind it.
    dt, t:
        Seconds since the frame before, and the time.
    drums:
        True from the first kick of a run until one is overdue.
    drop:
        Runs of kicks so far: 0 in the intro, 1 in the first drop and the break after it, then 2.
    since:
        Seconds since ``drums`` last changed.
    kicks:
        Seconds since each of the last eight kicks, newest first.
    chords:
        The same for the chord stabs, heard as rises of the middle of the spectrum.
    """

    def __init__(self, features: AudioFeatures) -> None:
        self.f = features
        self.t = self.dt = 0.0
        self.drums = False
        self.drop = 0
        self.since = 0.0
        self.kicks = [NEVER] * 8
        self.chords = [NEVER] * 4
        self._count = 0
        self._floor = 0.0

    def update(self, t: float) -> None:
        self.dt = dt = min(max(current_frame().dt, 0.0), 0.1)
        self.t = t
        f = self.f
        self.since += dt
        self.kicks = [min(a + dt, NEVER) for a in self.kicks]
        self.chords = [min(a + dt, NEVER) for a in self.chords]
        if f.kick_count > self._count:
            self.kicks = [f.kick_age, *self.kicks[:-1]]
        self._count = f.kick_count

        drums = self.kicks[0] < _OVERDUE
        if drums != self.drums:
            self.drums, self.since = drums, 0.0
            self.drop += drums

        mid = f.mid
        if mid > self._floor + 0.10 and self.chords[0] > 0.3:
            self.chords = [0.0, *self.chords[:-1]]
        if self.chords[0] < 0.15:
            self._floor = max(self._floor, mid)
        self._floor += (mid - self._floor) * (1.0 - math.exp(-dt / 0.12))

    @property
    def chord(self) -> float:
        """1 at a chord, fading over about a second."""
        return math.exp(-self.chords[0] / 0.45)


class Ease:
    """A number that follows its target, with ``tau`` seconds to close most of the gap."""

    def __init__(self, value: float, tau: float) -> None:
        self.value, self.tau = value, tau

    def to(self, target: float, dt: float, tau: float | None = None) -> float:
        self.value += (target - self.value) * (1.0 - math.exp(-dt / (tau or self.tau)))
        return self.value
