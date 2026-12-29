"""The tool that shows which pass of a patch costs the time."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result
from oblique.toolkit.session import open_renderer

_WARMUP_FRAMES = 30


@dataclass
class ProfileResult(Result):
    """What a patch's frames cost, as :meth:`oblique.core.profiler.Profiler.snapshot` describes.

    ``frame_ms`` is here the time until the GPU had finished each frame.
    """

    passes: list[dict[str, Any]]
    cpu: dict[str, float]
    frame_ms: dict[str, float]
    texture_bytes: int
    renderer: str

    def summary(self) -> str:
        lines = [f"{'module':<24} {'pass':<24} {'size':>11} {'calls':>6} {'gpu ms':>9}"]
        lines.extend(
            f"{row['module']:<24} {row['pass']:<24} {row['width']:>5}x{row['height']:<5} {row['calls']:>6g} "
            f"{row['gpu_ms']:>9.3f}"
            for row in self.passes
        )
        lines.append("cpu ms    " + "  ".join(f"{key} {value}" for key, value in self.cpu.items()))
        lines.append("frame ms  " + "  ".join(f"{key} {value}" for key, value in self.frame_ms.items()))
        lines.append(f"texture bytes  {self.texture_bytes}")
        lines.append(f"renderer  {self.renderer}")
        return "\n".join(lines)


@tool("profile", "Show which pass of a patch costs the time.", cli="profile")
def profile(
    *,
    patch: str,
    duration: float = 5.0,
    width: int = 1920,
    height: int = 1080,
    audio: str = "test:groove",
    set: dict[str, float] | None = None,
    params: str | None = None,
) -> ProfileResult:
    """Render a patch off screen and report the GPU time of each pass, the CPU time of the tick, uniform
    preparation, audio analysis and present, frame time percentiles and texture memory. Frames step 1/60 s
    from 10 s, after 30 unmeasured ones. On a software renderer, passes are timed with ctx.finish() instead
    of GPU timer queries.

    Args:
        duration: Seconds of patch time to measure.
    """
    from oblique.core.bench import FPS, START_SECONDS
    from oblique.core.frame import frame_count
    from oblique.core.profiler import percentiles

    if not duration > 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be > 0, got {duration}.")
    frames = max(1, frame_count(duration, FPS))
    frame_ms: list[float] = []
    with open_renderer(patch, width=width, height=height, audio=audio, set=set, params=params) as renderer:
        profiler = renderer.runner.profiler
        for index in range(_WARMUP_FRAMES + frames):
            if index == _WARMUP_FRAMES:
                profiler.enable(window=frames)
            began = time.perf_counter()
            renderer.step(START_SECONDS + index / FPS)
            renderer.ctx.finish()
            if index >= _WARMUP_FRAMES:
                frame_ms.append((time.perf_counter() - began) * 1000.0)
        profiler.flush()
        measured = profiler.snapshot()
    return ProfileResult(**{**measured, "frame_ms": percentiles(frame_ms)})
