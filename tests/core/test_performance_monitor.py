import time

import pytest

from oblique.core.performance_monitor import PerformanceMonitor


def test_performance_monitor_stats(monkeypatch):
    pm = PerformanceMonitor(window_size=2)

    times = iter([0.0, 0.01, 0.02, 0.03, 0.04, 0.05])
    monkeypatch.setattr(time, "perf_counter", lambda: next(times))

    pm.begin_frame()
    pm.end_frame()
    pm.begin_frame()
    pm.end_frame()

    stats = pm.get_stats()
    assert stats["frame_count"] == 2
    assert stats["avg_fps"] == pytest.approx(100.0, abs=1)
    assert stats["min_fps"] == pytest.approx(100.0, abs=1)
    assert stats["max_fps"] == pytest.approx(100.0, abs=1)

    pm.reset()
    assert pm.frame_count == 0
