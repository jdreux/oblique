import gc
import sys
import time
from collections import deque
from typing import Dict

import moderngl

try:
    import resource
except ImportError:
    resource = None
try:
    import psutil
except ImportError:
    psutil = None
from oblique.core.logger import debug


class PerformanceMonitor:
    """
    Performance monitoring utility for tracking frame rates and identifying bottlenecks.
    """

    def __init__(self, window_size: int = 60):
        """
        Initialize the performance monitor.

        Args:
            window_size: Number of frames to average for FPS calculation
        """
        self.window_size = window_size
        self.frame_times = deque(maxlen=window_size)
        self.last_frame_time = None
        self.frame_count = 0
        self.start_time = time.perf_counter()

        # Performance metrics
        self.min_fps = float("inf")
        self.max_fps = 0.0
        self.avg_fps = 0.0

    def begin_frame(self) -> None:
        """Mark the beginning of a frame."""
        self.last_frame_time = time.perf_counter()

    def end_frame(self) -> None:
        """Mark the end of a frame and update metrics."""
        if self.last_frame_time is not None:
            frame_time = time.perf_counter() - self.last_frame_time
            self.frame_times.append(frame_time)
            self.frame_count += 1

            # Update FPS metrics
            if len(self.frame_times) >= 2:
                current_fps = 1.0 / frame_time
                self.min_fps = min(self.min_fps, current_fps)
                self.max_fps = max(self.max_fps, current_fps)

                # Calculate average FPS over the window
                avg_frame_time = sum(self.frame_times) / len(self.frame_times)
                self.avg_fps = 1.0 / avg_frame_time

    def get_stats(self) -> Dict[str, float]:
        """
        Get current performance statistics.

        Returns:
            Dictionary containing FPS statistics
        """
        if len(self.frame_times) < 2:
            return {
                "avg_fps": 0.0,
                "min_fps": 0.0,
                "max_fps": 0.0,
                "frame_count": self.frame_count,
                "runtime": time.perf_counter() - self.start_time,
            }

        return {
            "avg_fps": self.avg_fps,
            "min_fps": self.min_fps,
            "max_fps": self.max_fps,
            "frame_count": self.frame_count,
            "runtime": time.perf_counter() - self.start_time,
            "frame_time_ms": (sum(self.frame_times) / len(self.frame_times)) * 1000,
        }

    def get_memory_usage_mb(self) -> str:
        """
        Get current process memory usage in MB as a string.
        Returns 'N/A' if not available.
        """
        # Prefer resource if available (works on Unix)
        if resource is not None:
            usage = resource.getrusage(resource.RUSAGE_SELF)
            # ru_maxrss is in kilobytes on Linux, bytes on macOS
            if sys.platform == "darwin":
                mem_mb = usage.ru_maxrss / (1024 * 1024)
            else:
                mem_mb = usage.ru_maxrss / 1024
            return f"{mem_mb:.1f} MB"
        elif psutil is not None:
            process = psutil.Process()
            mem_mb = process.memory_info().rss / (1024 * 1024)
            return f"{mem_mb:.1f} MB"
        else:
            return "N/A"

    def print_stats(self, every_n_frames: int = 60) -> None:
        """
        Print performance statistics every N frames.

        Args:
            every_n_frames: Print stats every N frames
        """
        if self.frame_count % every_n_frames == 0 and self.frame_count > 0:
            stats = self.get_stats()
            tex_count = sum(1 for o in gc.get_objects() if isinstance(o, moderngl.Texture))
            mem_usage = self.get_memory_usage_mb()
            # Print total run time and total number of frames played first
            debug(
                f"Total runtime: {stats['runtime']:.1f}s | Total frames: {stats['frame_count']} | "
                f"Memory: {mem_usage} | "
                f"Performance: {stats['avg_fps']:.1f} FPS avg, "
                f"{stats['min_fps']:.1f} min, {stats['max_fps']:.1f} max, "
                f"{stats['frame_time_ms']:.1f}ms avg frame time, "
                f"{tex_count} live textures"
            )

    def reset(self) -> None:
        """Reset all performance metrics."""
        self.frame_times.clear()
        self.last_frame_time = None
        self.frame_count = 0
        self.start_time = time.perf_counter()
        self.min_fps = float("inf")
        self.max_fps = 0.0
        self.avg_fps = 0.0
