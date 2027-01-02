"""The tool that shows two patches, or two versions of one, on the same moments of the same music."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_file, session

COLUMNS = 6
PAIRS = 2  # a row of a above a row of b, this many times
CELL_WIDTH = 256  # the sheet is as wide as a default contact sheet


@dataclass
class CompareResult(Result):
    sheet_path: ImagePath
    per_frame: list[dict[str, Any]]  # time, hash_distance and mean_absolute_difference (0 to 1)
    metrics_a: dict[str, float]
    metrics_b: dict[str, float]
    deltas: dict[str, float]  # b minus a
    identical: bool  # every compared frame is the same in 8 bits

    def summary(self) -> str:
        changes = ", ".join(f"{name} {value:+.4f}" for name, value in self.deltas.items())
        verdict = "identical" if self.identical else "different"
        return f"Wrote {self.sheet_path}\n{verdict}; b - a: {changes}"


@tool(
    "compare",
    "Render two patches on the same moments and show them side by side.",
    cli="compare",
    holds=lambda given: 2 * COLUMNS * PAIRS,
)
def compare(
    *,
    a: str,
    b: str,
    start: float = 0.0,
    duration: float | None = None,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set_a: dict[str, float] | None = None,
    set_b: dict[str, float] | None = None,
    warmup: float = 2.0,
    out_dir: str | None = None,
) -> CompareResult:
    """One image with two pairs of rows of 6 frames, a above b at the same times, and the audio under each pair.

    Both are rendered with the same size, audio, seed and times. git:<rev>:<patch> takes the patch and
    the project's own files from that git revision; the engine and built-in modules stay as they are now.
    take:<number>:<patch> takes the files and values of a take.

    Args:
        a: The patch before the change: a patch reference, git:<rev>:<patch> or take:<number>:<patch>.
        b: The patch after the change, in the same forms.
        start: Time of the first frame in seconds.
        duration: Length of the span in seconds. By default the rest of a's audio, at most 60,
            or 8 without audio.
        width: Width the frames are rendered at, before they are scaled to the sheet.
        height: Height the frames are rendered at.
        set_a: Values to set for a, by key.
        set_b: Values to set for b, by key.
        warmup: Seconds rendered before start, so trails and analysis are settled. 0 turns it off.
    """
    if fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"fps must be > 0, got {fps}.")
    if duration is not None and not duration > 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be > 0, got {duration}.")
    if not start >= 0:
        raise ObliqueError("USAGE_ERROR", f"start must be >= 0, got {start}.")

    from oblique.core import contact_sheet as sheet
    from oblique.core.sketchbook import opened

    options = {"width": width, "height": height, "audio": audio, "seed": seed, "warmup": warmup}
    runs = []
    with session():
        for patch, values in ((a, set_a), (b, set_b)):
            with (
                opened(patch) as (local, own),
                open_renderer(local, set={**own, **(values or {})}, **options) as renderer,
            ):
                if duration is None:  # a's span is b's span too
                    duration = sheet.default_duration(renderer, start)
                runs.append(
                    sheet.sample_run(
                        renderer,
                        start=start,
                        duration=duration,
                        fps=fps,
                        count=COLUMNS * PAIRS,
                        warmup=warmup,
                    )
                )
                # Draw from the track while its audio is open.
                if len(runs) == 1:
                    size = sheet.fit_cell(COLUMNS, 2 * PAIRS, CELL_WIDTH, width / height)
                    lanes = [_lane(runs[0], pair, size) for pair in range(PAIRS)]

    first, second = runs
    strips = []
    for pair in range(PAIRS):
        span = slice(pair * COLUMNS, (pair + 1) * COLUMNS)
        for name, run in (("A", first), ("B", second)):
            labels = [f"{name}  {sheet.time_label(t)}" for t in run.cell_times[span]]
            strips.append(sheet.draw_row(run.cells[span], labels, size, COLUMNS))
        strips.append(lanes[pair])
    path = output_file("compare", out_dir, "compare.png")
    image = sheet.stack(strips)
    try:
        image.save(path)
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc

    per_frame = [_difference(t, x, y) for t, x, y in zip(first.cell_times, first.cells, second.cells)]
    metrics_a, metrics_b = run_metrics(first), run_metrics(second)
    return CompareResult(
        sheet_path=ImagePath(path),
        per_frame=per_frame,
        metrics_a=metrics_a,
        metrics_b=metrics_b,
        deltas={name: metrics_b[name] - metrics_a[name] for name in metrics_a},
        identical=all(frame["mean_absolute_difference"] == 0 for frame in per_frame),
    )


def _lane(run: Any, pair: int, size: tuple[int, int]) -> Any:
    from oblique.core import contact_sheet as sheet

    times = run.cell_times[pair * COLUMNS : (pair + 1) * COLUMNS]
    end = run.start + (pair + 1) * run.duration / PAIRS
    return sheet.draw_lane(COLUMNS * size[0], times[0], end, run.track, times)


def _difference(t: float, before: Any, after: Any) -> dict[str, Any]:
    import numpy as np

    from oblique.core.frame_analysis import hash_distance, perceptual_hash

    seen_before, seen_after = ((np.clip(f[:, :, :3], 0.0, 1.0) * 255).astype(np.int16) for f in (before, after))
    return {
        "time": t,
        "hash_distance": hash_distance(perceptual_hash(before), perceptual_hash(after)),
        "mean_absolute_difference": float(np.abs(seen_after - seen_before).mean()) / 255.0,
    }


def run_metrics(run: Any) -> dict[str, float]:
    """Means over the compared frames, the motion of every frame and how it follows the audio."""
    from oblique.core.frame_analysis import analyze_frame

    cells = [analyze_frame(frame) for frame in run.cells]

    def mean(name: str) -> float:
        return sum(cell[name] for cell in cells) / len(cells)

    return {
        "brightness": mean("mean_brightness"),
        "saturation": mean("mean_saturation"),
        "edge_density": mean("edge_density"),
        "mean_motion": run.temporal["mean_motion"],
        "audio_correlation": run.reactivity["correlation"],
    }
