import time
from collections import deque


class PerformanceMonitor:
    """The times of the last frames, for the frame rate in the log and the live control panel."""

    def __init__(self, window_size: int = 60):
        """
        Args:
            window_size: Number of frames to average over
        """
        self.frame_times: deque[float] = deque(maxlen=window_size)
        self.last_frame_time: float | None = None

    def begin_frame(self) -> None:
        """Mark the beginning of a frame."""
        self.last_frame_time = time.perf_counter()

    def end_frame(self) -> None:
        """Mark the end of a frame."""
        if self.last_frame_time is not None:
            self.frame_times.append(time.perf_counter() - self.last_frame_time)

    def get_stats(self) -> dict[str, float]:
        """The mean frame time over the window and the frame rate it allows; zeros before a frame."""
        mean = sum(self.frame_times) / len(self.frame_times) if self.frame_times else 0.0
        return {"avg_fps": 1.0 / mean if mean else 0.0, "frame_time_ms": mean * 1000.0}
