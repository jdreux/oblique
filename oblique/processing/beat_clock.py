"""Beats and bars for a patch, from the clock of the gear that plays or else from a tempo."""

from __future__ import annotations

import math
from collections.abc import Callable

from oblique.core.frame import FrameContext, GearTime
from oblique.processing.base_processing_operator import BaseProcessingOperator

_VALUES = ("beat", "phase", "bar", "bar_phase", "bpm")


class BeatClock(BaseProcessingOperator[GearTime]):
    """
    Where the music is, counted in beats.

    In a show it follows the MIDI clock, start and stop of a sequencer such as an Elektron Tonverk.
    Without one, and in every render, it counts beats at *bpm* from time zero, so a patch looks the
    same there every time::

        beat = BeatClock(bpm=126)
        ring = RingModule(RingParams(..., rotation=beat.over(16), glow=beat.pulse()))

    Attributes
    ----------
    beat:
        Beats since the start, with their fraction. It holds while the gear is stopped.
    phase, bar_phase:
        0 to 1 through the beat and through the bar.
    bar:
        Whole bars since the start, from 0.
    bpm:
        The tempo.
    playing:
        False while the gear is stopped.
    synced:
        True while a clock is coming in.
    """

    def __init__(self, bpm: float = 120.0, beats_per_bar: int = 4) -> None:
        super().__init__()
        if not bpm > 0 or beats_per_bar < 1:
            raise ValueError("bpm and beats_per_bar must be above 0.")
        self._own_bpm = float(bpm)
        self.beats_per_bar = beats_per_bar

    def compute(self, frame: FrameContext) -> GearTime:
        if frame.gear is not None:
            return frame.gear
        return GearTime(beat=max(0.0, frame.t) * self._own_bpm / 60.0, bpm=self._own_bpm, playing=True, synced=False)

    @property
    def beat(self) -> float:
        return self.process().beat

    @property
    def phase(self) -> float:
        return self.beat % 1.0

    @property
    def bar(self) -> int:
        return int(self.beat // self.beats_per_bar)

    @property
    def bar_phase(self) -> float:
        return self.beat / self.beats_per_bar % 1.0

    @property
    def bpm(self) -> float:
        return self.process().bpm

    @property
    def playing(self) -> bool:
        return self.process().playing

    @property
    def synced(self) -> bool:
        return self.process().synced

    def bind(self, name: str) -> Callable[[], float]:
        """One of the numbers above as a function, for use as a module's value."""
        if name not in _VALUES:
            raise AttributeError(f"BeatClock has no number '{name}'. Valid names: {', '.join(_VALUES)}.")
        return lambda: float(getattr(self, name))

    def over(self, beats: float) -> Callable[[], float]:
        """A function that goes from 0 to 1 once in every *beats* beats, for use as a module's value."""
        return lambda: self.beat / beats % 1.0

    def pulse(self, beats: float = 1.0, decay_s: float = 0.12) -> Callable[[], float]:
        """A function that is 1 on every *beats*-th beat and then fades, for use as a module's value.

        *decay_s* is the time in which it falls to about a third. It is 0 while the gear is stopped.
        """

        def read() -> float:
            now = self.process()
            seconds = now.beat % beats * 60.0 / now.bpm
            return math.exp(-seconds / decay_s) if now.playing else 0.0

        return read
