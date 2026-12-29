"""Where a frame's time goes: GPU time per pass, and CPU time per part of the frame.

A :class:`~oblique.core.runner.FrameRunner` owns a :class:`Profiler`, off until :meth:`Profiler.enable`.
While it draws a frame, the engine marks its work with :func:`gpu` and :func:`cpu`, which do nothing
otherwise.

GPU time comes from a timer query around each pass's own draw. A query's result is read a few frames
later, so that reading it does not stall the pipeline, and the query is then used again. Where the
driver refuses queries, and on software renderers, whose queries do not count the drawing, a pass is
timed on the CPU between two ``ctx.finish()`` calls, which does stall.

Each CPU section counts its own time only: what a nested section or a draw takes is not counted again
in the section around it. So the audio analysis that a tick or a ``prepare_uniforms`` asks for is in
``audio`` alone.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import moderngl
import numpy as np

if TYPE_CHECKING:
    from oblique.core.targets import TargetPool

CPU_SECTIONS = ("tick", "uniforms", "audio", "present")
_READ_DELAY = 4  # frames between issuing a query and reading it
_SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "swiftshader", "software")
_OFF = nullcontext()

_active: Profiler | None = None  # the profiler of the frame being drawn, if it is on

# Module class name, module uid, pass name, width, height
PassKey = tuple[str, int, str, int, int]


def gpu(module: str, uid: int, name: str, width: int, height: int) -> AbstractContextManager[None]:
    """Time the draw inside as pass *name* of a module. Draws must not nest."""
    return _OFF if _active is None else _active._gpu((module, uid, name, width, height))


def cpu(section: str) -> AbstractContextManager[None]:
    """Count the CPU time inside as *section*, one of :data:`CPU_SECTIONS`."""
    return _OFF if _active is None else _active._cpu(section)


@dataclass
class _Frame:
    gpu_ms: dict[PassKey, float] = field(default_factory=dict)
    calls: dict[PassKey, int] = field(default_factory=dict)
    cpu_ms: dict[str, float] = field(default_factory=dict)
    queries: list[tuple[PassKey, moderngl.Query]] = field(default_factory=list)
    frame_ms: float = 0.0


class Profiler:
    """Times the frames of one GL context. Off, it issues no queries."""

    def __init__(self, ctx: moderngl.Context, pool: TargetPool) -> None:
        self.ctx = ctx
        self.enabled = False
        self.queries = False  # GPU time from timer queries, or else from ctx.finish()
        self._pool = pool
        self._free: list[moderngl.Query] = []  # ModernGL cannot release a query, so they are kept
        self._frames: deque[_Frame] = deque()  # read and complete
        self._pending: deque[_Frame] = deque()  # drawn, their queries not yet read
        self._current = _Frame()
        self._nested_ms: list[float] = []  # per open section, the time of those inside it

    def enable(self, window: int = 600) -> None:
        """Start afresh, keeping the last *window* frames."""
        self.enabled = True
        self.queries = self._queries_work()
        self._frames = deque(maxlen=window)
        self._pending.clear()

    def disable(self) -> None:
        """Stop timing. What was measured stays readable."""
        self.flush()
        self.enabled = False

    @contextmanager
    def frame(self) -> Iterator[None]:
        """Time one frame. The frame loop wraps each step in this."""
        global _active
        if not self.enabled:
            yield
            return
        self._current = _Frame()
        _active = self
        began = time.perf_counter()
        try:
            yield
        finally:
            _active = None
            self._current.frame_ms = (time.perf_counter() - began) * 1000.0
            self._pending.append(self._current)
            while len(self._pending) > (_READ_DELAY if self.queries else 0):
                self._read_oldest()

    def flush(self) -> None:
        """Read the frames still waiting for their queries. May wait for the GPU."""
        while self._pending:
            self._read_oldest()

    def snapshot(self) -> dict[str, Any]:
        """What the frames read so far cost, as plain JSON-ready data.

        ``passes`` holds a mean per frame for each pass and size, the dearest first. ``cpu`` holds
        the mean milliseconds per frame of each section, and ``frame_ms`` percentiles of the time
        the CPU spent on a frame.
        """
        count = max(1, len(self._frames))
        gpu_ms: dict[PassKey, float] = {}
        calls: dict[PassKey, int] = {}
        for frame in self._frames:
            for key, ms in frame.gpu_ms.items():
                gpu_ms[key] = gpu_ms.get(key, 0.0) + ms
                calls[key] = calls.get(key, 0) + frame.calls[key]
        names = _module_names(gpu_ms)
        passes = [
            {
                "module": names[key[0], key[1]],
                "pass": key[2],
                "gpu_ms": round(ms / count, 3),
                "calls": round(calls[key] / count, 3),
                "width": key[3],
                "height": key[4],
            }
            for key, ms in sorted(gpu_ms.items(), key=lambda item: -item[1])
        ]
        return {
            "passes": passes,
            "cpu": {
                section: round(sum(frame.cpu_ms.get(section, 0.0) for frame in self._frames) / count, 3)
                for section in CPU_SECTIONS
            },
            "frame_ms": percentiles([frame.frame_ms for frame in self._frames]),
            "texture_bytes": self._pool.stats.bytes,
            "renderer": self.ctx.info["GL_RENDERER"],
        }

    def _queries_work(self) -> bool:
        if any(name in self.ctx.info["GL_RENDERER"].lower() for name in _SOFTWARE_RENDERERS):
            return False
        try:
            query = self._query()
            with query:
                pass
        except moderngl.Error:
            return False
        self._free.append(query)
        return True

    def _query(self) -> moderngl.Query:
        return self._free.pop() if self._free else self.ctx.query(time=True)

    def _read_oldest(self) -> None:
        frame = self._pending.popleft()
        for key, query in frame.queries:
            frame.gpu_ms[key] = frame.gpu_ms.get(key, 0.0) + query.elapsed / 1e6
            self._free.append(query)
        frame.queries.clear()
        self._frames.append(frame)

    @contextmanager
    def _gpu(self, key: PassKey) -> Iterator[None]:
        frame = self._current
        frame.calls[key] = frame.calls.get(key, 0) + 1
        with self._section():
            if self.queries:
                query = self._query()
                frame.queries.append((key, query))
                with query:
                    yield
                return
            self.ctx.finish()
            began = time.perf_counter()
            try:
                yield
                self.ctx.finish()
            finally:
                frame.gpu_ms[key] = frame.gpu_ms.get(key, 0.0) + (time.perf_counter() - began) * 1000.0

    @contextmanager
    def _cpu(self, section: str) -> Iterator[None]:
        with self._section() as own_ms:
            yield
        self._current.cpu_ms[section] = self._current.cpu_ms.get(section, 0.0) + own_ms[0]

    @contextmanager
    def _section(self) -> Iterator[list[float]]:
        """Time a section. The list yielded holds, afterwards, its time without the sections inside."""
        own_ms = [0.0]
        self._nested_ms.append(0.0)
        began = time.perf_counter()
        try:
            yield own_ms
        finally:
            elapsed = (time.perf_counter() - began) * 1000.0
            own_ms[0] = elapsed - self._nested_ms.pop()
            if self._nested_ms:
                self._nested_ms[-1] += elapsed


def percentiles(values: list[float]) -> dict[str, float]:
    """The p50, p95 and p99 of *values*, zeros if there are none."""
    points = np.percentile(values, (50, 95, 99)) if values else (0.0, 0.0, 0.0)
    return {name: round(float(value), 3) for name, value in zip(("p50", "p95", "p99"), points)}


def _module_names(keys: dict[PassKey, float]) -> dict[tuple[str, int], str]:
    """Name each module after its class in snake case without ``Module``; later ones of a class get ``_2``."""
    names: dict[tuple[str, int], str] = {}
    counts: dict[str, int] = {}
    for module, uid in sorted({(key[0], key[1]) for key in keys}, key=lambda item: item[1]):
        base = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", module.removesuffix("Module")).lower()
        counts[base] = counts.get(base, 0) + 1
        names[module, uid] = base if counts[base] == 1 else f"{base}_{counts[base]}"
    return names
