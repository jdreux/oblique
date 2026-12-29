import time

import pytest

from oblique.core.performance_monitor import PerformanceMonitor


def test_performance_monitor_stats(monkeypatch):
    pm = PerformanceMonitor(window_size=2)
    assert pm.get_stats() == {"avg_fps": 0.0, "frame_time_ms": 0.0}

    times = iter([0.0, 0.5, 1.0, 1.01, 2.0, 2.03])
    monkeypatch.setattr(time, "perf_counter", lambda: next(times))
    for _ in range(3):
        pm.begin_frame()
        pm.end_frame()

    # Only the last two frames, of 10 and 30 ms, are kept.
    stats = pm.get_stats()
    assert stats["frame_time_ms"] == pytest.approx(20.0)
    assert stats["avg_fps"] == pytest.approx(50.0)
