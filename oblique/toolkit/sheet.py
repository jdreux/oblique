"""The tool that shows a patch across a piece of music in one image."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oblique.core.errors import ObliqueError, add_warning
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_folder


@dataclass
class SheetResult(Result):
    path: ImagePath
    width: int
    height: int
    frames: list[dict[str, Any]]  # time and analyze_frame metrics of each cell
    temporal: dict[str, Any]  # analyze_temporal over every frame of the span, at 64x36
    audio_reactivity: dict[str, Any]  # correlation, lag_frames and the kicks in the span
    burst_paths: list[ImagePath]

    def summary(self) -> str:
        a = self.audio_reactivity
        lines = [
            f"Wrote {self.path}",
            f"{len(self.frames)} cells, {self.width}x{self.height}, motion {self.temporal['mean_motion']:.4f}",
            f"audio correlation {a['correlation']:.2f} at {a['lag_frames']} frames, {len(a['kicks'])} kicks",
        ]
        return "\n".join(lines + [f"Wrote {path}" for path in self.burst_paths])


@tool("contact_sheet", "Render a patch over time into one image.", cli="sheet")
def contact_sheet(
    *,
    patch: str,
    start: float = 0.0,
    duration: float | None = None,
    columns: int = 6,
    rows: int = 4,
    cell_width: int = 256,
    bursts: list[str] | None = None,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    warmup: float = 2.0,
    out_dir: str | None = None,
) -> SheetResult:
    """Frames evenly spaced over a span, in reading order, with the audio drawn under each row.

    Every frame of the span is rendered in order. Under each row, the grey shape is the loudness,
    an orange tick is a kick and a white triangle is the time of a cell.

    Args:
        start: Time of the first cell in seconds.
        duration: Length of the span in seconds. By default the rest of the audio, at most 60,
            or 8 without audio.
        columns: Cells in a row.
        rows: Rows of cells.
        cell_width: Width of a cell in pixels. Made smaller to keep the sheet within 1568 pixels.
        bursts: Times in seconds, or the word kicks for two kicks of the span. Each gives one more
            image of 8 consecutive frames, to judge motion.
        width: Width the frames are rendered at, before they are scaled to the cell.
        height: Height the frames are rendered at. With width it sets the shape of a cell.
        warmup: Seconds rendered before start, so trails and analysis are settled. 0 turns it off.
    """
    if fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"fps must be > 0, got {fps}.")
    if duration is not None and not duration > 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be > 0, got {duration}.")
    if not start >= 0:
        raise ObliqueError("USAGE_ERROR", f"start must be >= 0, got {start}.")

    from oblique.core import contact_sheet as sheet

    with open_renderer(
        patch,
        width=width,
        height=height,
        audio=audio,
        seed=seed,
        warmup=warmup,
        set=set,
        params=params,
        preset=preset,
    ) as renderer:
        size = sheet.fit_cell(columns, rows, cell_width, width / height)
        span = duration if duration is not None else sheet.default_duration(renderer, start)
        run = sheet.sample_run(
            renderer,
            start=start,
            duration=span,
            fps=fps,
            count=columns * rows,
            bursts=bursts or [],
            warmup=warmup,
        )
        metrics = [{"time": t, **renderer.measure(frame, t)} for t, frame in zip(run.cell_times, run.cells)]

        strips = []
        for row in range(rows):
            times = run.cell_times[row * columns : (row + 1) * columns]
            frames = run.cells[row * columns : (row + 1) * columns]
            left, right = times[0], start + (row + 1) * span / rows
            strips.append(sheet.draw_row(frames, [sheet.time_label(t) for t in times], size, columns))
            strips.append(sheet.draw_lane(columns * size[0], left, right, run.track, times))
        image = sheet.stack(strips)

        folder = output_folder("contact_sheet", out_dir)
        path = _save(image, folder / "sheet.png")
        burst_paths = []
        for number, (times, frames) in enumerate(run.bursts):
            # The same size whatever the sheet's own cells are.
            cell = sheet.fit_cell(sheet.BURST_FRAMES, 1, sheet.BURST_CELL_WIDTH, width / height)
            labels = [sheet.time_label(t, decimals=2) for t in times]
            strip = sheet.draw_row(frames, labels, cell, sheet.BURST_FRAMES)
            burst_paths.append(_save(strip, folder / f"burst_{number}.png"))
        if "kicks" in (bursts or []) and not run.reactivity["kicks"]:
            add_warning(ObliqueError("USAGE_ERROR", "No kick was heard, so bursts=kicks made no strip."))
        return SheetResult(path, image.width, image.height, metrics, run.temporal, run.reactivity, burst_paths)


def _save(image: Any, path: Any) -> ImagePath:
    try:
        image.save(path)
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
    return ImagePath(path)
