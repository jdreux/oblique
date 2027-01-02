"""Reads the music as the pieces need it: hits with their age, drops and breaks, and slow clocks.

``AudioFeatures.groove`` turns on at the third kick. A picture that changes scene should turn on the
first, so :class:`Score` goes by the time since the last kick.
"""

from __future__ import annotations

import math

from oblique.core.frame import current_frame, frame_serial
from oblique.core.listening import heard
from oblique.processing.audio_features import AudioFeatures

NEVER = 99.0  # age of a hit that has not happened
_OVERDUE = 0.75  # seconds without a kick after which the drums have stopped


class Score:
    """Hits with their age, and the runs of kicks that make drops and breaks.

    There is nothing to call: the first read in a frame brings it up to date. A patch that stages itself
    by ``since`` should read it in every frame, or time spent unread is lost.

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
        self._t = self._dt = 0.0
        self._drums = False
        self._drop = 0
        self._since = 0.0
        self._kicks = [NEVER] * 8
        self._chords = [NEVER] * 4
        self._serial: int | None = None  # the frame it is up to date for
        self._count = 0
        self._floor = 0.0

    def update(self, t: float) -> None:
        """Move on to the frame at *t*. Reading an attribute does this by itself."""
        self._serial = frame_serial()
        self._dt = dt = min(max(current_frame().dt, 0.0), 0.1)
        self._t = t
        f = self.f
        self._since += dt
        self._kicks = [min(a + dt, NEVER) for a in self._kicks]
        self._chords = [min(a + dt, NEVER) for a in self._chords]
        if f.kick_count > self._count:
            self._kicks = [f.kick_age, *self._kicks[:-1]]
        self._count = f.kick_count

        drums = self._kicks[0] < _OVERDUE
        if drums != self._drums:
            self._drums, self._since = drums, 0.0
            self._drop += drums

        mid = f.mid
        if mid > self._floor + 0.10 and self._chords[0] > 0.3:
            self._chords = [0.0, *self._chords[:-1]]
        if self._chords[0] < 0.15:
            self._floor = max(self._floor, mid)
        self._floor += (mid - self._floor) * (1.0 - math.exp(-dt / 0.12))

    def _read(self) -> Score:
        serial = frame_serial()
        if serial is not None and serial != self._serial:
            self.update(current_frame().t)
        return self

    @property
    def t(self) -> float:
        return self._read()._t

    @property
    def dt(self) -> float:
        return self._read()._dt

    @heard
    def drums(self) -> bool:
        return self._read()._drums

    @heard
    def drop(self) -> int:
        return self._read()._drop

    @heard
    def since(self) -> float:
        return self._read()._since

    @heard
    def kicks(self) -> list[float]:
        return self._read()._kicks

    @heard
    def chords(self) -> list[float]:
        return self._read()._chords

    @heard
    def chord(self) -> float:
        """1 at a chord, fading over about a second."""
        return math.exp(-self.chords[0] / 0.45)
