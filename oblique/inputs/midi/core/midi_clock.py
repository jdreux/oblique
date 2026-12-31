"""Musical time from a MIDI clock: where in the bar a drum machine or sequencer is.

:class:`MidiClock` takes the messages that came since the last frame, which carry no time of their
own, and works out the position between them. A clock ticks 24 times a beat, about every 20 ms, so a
position read off the last tick alone would jitter by more than a frame.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from typing import Any

from oblique.core.frame import GearTime

TICKS = 24  # in a beat
SPAN = 2.0  # seconds of ticks that tempo and position are worked out from
SHORT_SPAN = 0.25  # the least that will do, and what is kept when the tempo has jumped
JUMP = 1.5  # ticks between what was expected and what came, above which the tempo has jumped
LOST = 0.3  # seconds without a tick, longer than the slowest tempo needs
GONE = 2.0  # seconds without a tick after which another device may take over

_KINDS = ("clock", "start", "stop", "continue", "songpos")


class MidiClock:
    """
    Follows the clock of one device: the first that sends one, until it has been silent for 2 seconds,
    or is stopped and another one starts.

    Call :meth:`update` once per frame, then :meth:`read`. *now* is real time in seconds. ``start``
    puts beat 0 on the next tick, ``stop`` holds the position and ``continue`` goes on from there. A
    clock that is already running when the show opens counts as playing, from beat 0 at its first
    tick, as nothing in it says where the bar is. If the ticks stop without a ``stop``, the position
    goes on at the last tempo; after a ``stop`` it waits for the next tick.

    A song position says where the device's next ``continue`` goes on, also when it comes before this
    clock follows that device.
    """

    def __init__(self) -> None:
        self.device: str | None = None
        self._positions: dict[str, int] = {}  # where each device said its next continue goes on
        self._forget()

    def _forget(self) -> None:
        self.playing = False
        self._started = False  # whether it was ever told to start or stop
        self._tick = -1  # number of the last tick that came
        self._ticked_at = float("-inf")
        self._origin = 0  # the tick that is beat 0
        self._waiting = False  # whether the ticks ceased while stopped, so the next one is where it goes on
        self._stopped_at = -1  # the last tick played before a stop, counted from beat 0
        self._samples: deque[tuple[float, int]] = deque()  # when a frame looked, and the last tick then
        self._line: tuple[float, float, float] | None = None  # position in ticks at a time, and ticks a second
        self._beat = 0.0  # as last read; it does not go back

    def update(self, messages: Iterable[tuple[str, Any]], now: float) -> None:
        """Take in the messages that have come, each with the name of its device."""
        for device, message in messages:
            kind = getattr(message, "type", None)
            if kind not in _KINDS:
                continue
            if kind == "songpos":
                self._positions[device] = message.pos
            position = self._positions.get(device)
            if kind in ("start", "stop", "continue"):  # the device moves on from there, followed or not
                self._positions.pop(device, None)
            if self._listens_to(device, kind, now):
                self._receive(kind, position, now)
        self._sample(now)

    def _listens_to(self, device: str, kind: str, now: float) -> bool:
        if device == self.device:
            return True
        if kind not in ("clock", "start", "continue"):
            return False
        gone = now - self._ticked_at > GONE
        if self.device is None or gone or (kind != "clock" and not self.playing):
            self.device = device
            self._forget()
            return True
        return False

    def _receive(self, kind: str, position: int | None, now: float) -> None:
        if kind == "clock":
            self._count(now)
        elif kind == "songpos":
            self._locate(position)
            if self.playing:
                self._resume()
        elif kind == "stop":
            if self.playing:
                self._stopped_at = self._tick - self._origin
            self.playing, self._started = False, True
        else:
            if kind == "start":
                self._locate(0)
            elif position is not None:
                self._locate(position)
            self._resume()

    def _locate(self, position: int) -> None:
        """Go on from *position*, in sixteenths, at the next tick."""
        self._stopped_at = position * TICKS // 4 - 1
        self._beat = position / 4

    def _resume(self) -> None:
        self._origin = self._tick - self._stopped_at
        self.playing = self._started = True

    def _count(self, now: float) -> None:
        if self._waiting or now - self._ticked_at > LOST:
            self._samples.clear()
            if self._line is not None:
                # If ticks were lost while it played, it went on meanwhile.
                if self.playing and not self._waiting and self._tick >= self._origin:
                    self._tick = max(self._tick, round(self._expected(now)) - 1)
                self._line = (now, self._tick + 1.0, self._line[2])
        self._waiting = False
        self._tick += 1
        self._ticked_at = now
        if not self._started:
            self.playing = True

    def _sample(self, now: float) -> None:
        silence = now - self._ticked_at
        samples = self._samples
        if silence > LOST or (self._line is not None and silence * self._line[2] > 1.5):
            if not self.playing:
                self._waiting = True
            # A tick is overdue. Frames that waited for it would make the clock seem slow.
            due = self._ticked_at + 1.0 / self._line[2] if self._line is not None else self._ticked_at
            if samples and samples[-1][0] > due:
                while samples and samples[-1][0] > due:
                    samples.pop()
                self._fit()
            return
        samples.append((now, self._tick))
        while now - samples[0][0] > SPAN:
            samples.popleft()
        if self._line is not None and abs(self._expected(now) - self._tick - 0.5) > JUMP:
            while now - samples[0][0] > SHORT_SPAN * 1.2:
                samples.popleft()
        self._fit()

    def _fit(self) -> None:
        """A straight line through the samples. On average half a tick has passed since the last one."""
        samples = self._samples
        if not samples or samples[-1][0] - samples[0][0] < SHORT_SPAN or samples[-1][1] - samples[0][1] < 3:
            return
        n, now = len(samples), samples[-1][0]
        mean_t = sum(t - now for t, _ in samples) / n
        mean_tick = sum(tick for _, tick in samples) / n
        spread = sum((t - now - mean_t) ** 2 for t, _ in samples)
        rate = sum((t - now - mean_t) * (tick - mean_tick) for t, tick in samples) / spread
        if rate > 0:
            self._line = (now, mean_tick + 0.5 - rate * mean_t, rate)

    def _expected(self, now: float) -> float:
        at, tick, rate = self._line
        return tick + (now - at) * rate

    def read(self, now: float) -> GearTime | None:
        """The position at *now*, which may be a little ahead. ``None`` until the tempo is known."""
        if self._line is None:
            return None
        if self.playing and not self._waiting:
            beat = max(0.0, (self._expected(now) - self._origin) / TICKS)
            self._beat = max(self._beat, beat)
        synced = now - self._ticked_at <= LOST
        return GearTime(beat=self._beat, bpm=self._line[2] * 60.0 / TICKS, playing=self.playing, synced=synced)
