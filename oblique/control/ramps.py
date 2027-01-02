"""Moving values to a target over time."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from oblique.core.param_store import ParamStore

if TYPE_CHECKING:
    from oblique.core.runner import FrameRunner


class FrameTime:
    """Tells, before each frame, how much patch time has passed since the time before."""

    def __init__(self, runner: FrameRunner) -> None:
        self._runner = runner
        self._seen: object = None

    def passed(self) -> float:
        """The ``dt`` of the frame drawn since the last call, 0 without one."""
        last = self._runner.last
        if last is None or last.frame is self._seen:
            return 0.0
        self._seen = last.frame
        return last.frame.dt


@dataclass
class _Ramp:
    start: float
    target: float
    seconds: float
    elapsed: float = 0.0


class Ramps:
    """
    Moves values of *store* linearly to their targets, as :meth:`advance` is told of time.

    Whole numbers and switches change at the halfway point. A ramp ends early when its value is set
    by anything else, or is gone after a reload.
    """

    def __init__(self, store: ParamStore) -> None:
        self._store = store
        self._running: dict[str, _Ramp] = {}
        self._writing = False
        self._stop_watching = store.watch(self._on_set)

    def start(self, targets: Mapping[str, float], seconds: float) -> None:
        """Move every value of *targets* from where it is now. At once if *seconds* is 0."""
        for key, target in targets.items():
            entry = self._store.entry(key)
            if seconds <= 0:
                self._store.set(key, target)
            else:
                self._running[key] = _Ramp(entry.value, max(entry.min, min(entry.max, target)), seconds)

    def advance(self, dt: float) -> None:
        """Let *dt* seconds pass."""
        for key, ramp in list(self._running.items()):
            if key not in self._store:
                del self._running[key]
                continue
            ramp.elapsed += dt
            share = min(1.0, ramp.elapsed / ramp.seconds)
            entry = self._store.entry(key)
            if entry.kind == "bool" or (entry.kind == "int" and not entry.bound):
                if share >= 0.5:
                    del self._running[key]
                    self._write(key, ramp.target)
                continue
            if share >= 1.0:
                del self._running[key]
            self._write(key, ramp.target if share >= 1.0 else ramp.start + (ramp.target - ramp.start) * share)

    def stop(self, key: str) -> None:
        """Leave *key* where it is now, if it is on its way."""
        self._running.pop(key, None)

    def close(self) -> None:
        self._running.clear()
        self._stop_watching()

    def __contains__(self, key: str) -> bool:
        return key in self._running

    def __len__(self) -> int:
        return len(self._running)

    def _write(self, key: str, value: float) -> None:
        self._writing = True
        try:
            self._store.set(key, value)
        finally:
            self._writing = False

    def _on_set(self, key: str, value: float) -> None:
        if not self._writing:
            self._running.pop(key, None)
