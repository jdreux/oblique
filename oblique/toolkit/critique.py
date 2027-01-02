"""``oblique critique``: pictures of a patch and the faults that can be measured, such as clipping and flashing.

It gives no score and calls no model. Whether the patch looks good is the artist's to say.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_folder, session

if TYPE_CHECKING:
    from oblique.core.look import HardCheck, SectionHashes

COLUMNS, ROWS = 6, 4
CELL_WIDTH = 256
BURST_COLUMNS = 4  # a burst is two rows of four, so that a cell is large enough to see the finish
BURST_CELL_WIDTH = 384
SILENT_SECONDS = 48.0  # shown of a patch without audio: a cell every two seconds
_GROOVE = "test:groove"


@dataclass
class CritiquePacket(Result):
    """The pictures to look at and what was measured. ``packet.json`` holds the same."""

    patch: str
    audio: str  # the audio source used; "none" for a patch without sound
    start: float
    duration: float
    values: dict[str, float]  # set for the run with set and params
    sheet_path: ImagePath
    burst_paths: list[ImagePath]  # two bursts of 8 consecutive frames, from kicks where there are any
    packet_path: str
    hard_checks: list[HardCheck]
    metrics: dict[str, Any]

    def summary(self) -> str:
        width = max(len(check.code) for check in self.hard_checks)
        lines = [f"Look at {self.sheet_path}", *(f"Look at {path}" for path in self.burst_paths)]
        for check in self.hard_checks:
            value = "" if check.value is None else f"{check.value:g} ({check.rule}): "
            status = check.status.replace("_", " ")
            lines.append(f"{status:<14}  {check.code:<{width}}  {value}{check.detail}")
        lines.append(f"Wrote {self.packet_path}")
        return "\n".join(lines)


@tool(
    "critique",
    "Show a patch over time and up close, and check it for faults such as clipping and flashing.",
    cli="critique",
    holds=lambda given: COLUMNS * ROWS + 16,  # two bursts of 8
)
def critique(
    *,
    patch: str,
    start: float = 0.0,
    duration: float | None = None,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "test:groove",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    warmup: float = 2.0,
    out_dir: str | None = None,
) -> CritiquePacket:
    """Render the patch once and return a contact sheet, two bursts of consecutive frames and fault checks.

    It gives no score. A failed check is a question to answer, not always a fault: docs/look/README.md
    says what each one measures.

    Args:
        start: Time of the first frame shown, in seconds.
        duration: Seconds covered. By default the rest of the audio, at most 60, or 48 without audio.
        warmup: Seconds rendered before start, so trails and analysis are settled. 0 turns it off.
    """
    from oblique.core.param_store import merge_values

    values = merge_values(set, params)
    if fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"fps must be > 0, got {fps}.")
    if duration is not None and not duration > 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be > 0, got {duration}.")
    if not start >= 0:
        raise ObliqueError("USAGE_ERROR", f"start must be >= 0, got {start}.")
    options = {"width": width, "height": height, "seed": seed, "set": set, "params": params}
    with session():
        return _packet(patch, start, duration, fps, audio, warmup, values, options, out_dir)


def _packet(
    patch: str,
    start: float,
    duration: float | None,
    fps: int,
    audio: str,
    warmup: float,
    values: dict[str, float],
    options: dict[str, Any],
    out_dir: str | None,
) -> CritiquePacket:
    from oblique.core import contact_sheet as sheet
    from oblique.core import look
    from oblique.toolkit.check import FLASH_SWING, FLASHES_PER_SECOND, most_swings
    from oblique.toolkit.compare import run_metrics
    from oblique.toolkit.sheet import save_picture

    aspect = options["width"] / options["height"]
    meter = look.LookMeter(fps)
    with open_renderer(patch, audio=audio, warmup=warmup, **options) as renderer:
        has_audio = renderer.patch.audio_output is not None
        if duration is None:
            duration = sheet.default_duration(renderer, start) if has_audio else SILENT_SECONDS
        run = sheet.sample_run(
            renderer,
            start=start,
            duration=duration,
            fps=fps,
            count=COLUMNS * ROWS,
            bursts=[sheet.KICKS_OR_EVEN],
            warmup=warmup,
            observe=meter.add,
        )
        folder = output_folder("critique", out_dir)
        cell = sheet.fit_cell(COLUMNS, ROWS, CELL_WIDTH, aspect)
        sheet_path = save_picture(sheet.draw_sheet(run, cell, COLUMNS, ROWS), folder / "sheet.png")

    burst_paths = []
    cell = sheet.fit_cell(BURST_COLUMNS, sheet.BURST_FRAMES // BURST_COLUMNS, BURST_CELL_WIDTH, aspect)
    for number, (times, frames) in enumerate(run.bursts):
        labels = [sheet.time_label(t, decimals=2) for t in times]
        rows = [
            sheet.draw_row(frames[i : i + BURST_COLUMNS], labels[i : i + BURST_COLUMNS], cell, BURST_COLUMNS)
            for i in range(0, len(frames), BURST_COLUMNS)
        ]
        burst_paths.append(save_picture(sheet.stack(rows), folder / f"burst_{number}.png"))

    sections = None
    if has_audio:
        covered = audio == _GROOVE and start <= look.GROOVE[0] and start + duration > look.BREAKDOWN[1]
        sections = meter.sections if covered else _sections(patch, fps, options)
    heard = run.track is not None and float(run.track.onset.max()) > 0.0
    checks = [
        meter.true_black(),
        meter.highlight_clip(),
        meter.hue_families(),
        look.flash_rate(most_swings(meter.brightness, fps), FLASHES_PER_SECOND, FLASH_SWING),
        look.audio_link(run.reactivity, heard),
        look.section_contrast(sections),
        look.dead_area(run.small),
    ]
    packet = CritiquePacket(
        patch=patch,
        audio=audio if has_audio else "none",
        start=start,
        duration=duration,
        values=values,
        sheet_path=sheet_path,
        burst_paths=burst_paths,
        packet_path=str(folder / "packet.json"),
        hard_checks=checks,
        metrics={
            **run_metrics(run),
            "peak_motion": run.temporal["peak_motion"],
            "lag_frames": run.reactivity["lag_frames"],
            "kicks": len(run.reactivity["kicks"]),
        },
    )
    _write_json(folder / "packet.json", packet.to_dict())
    return packet


def _sections(patch: str, fps: int, options: dict[str, Any]) -> SectionHashes:
    """The groove and the breakdown of ``test:groove``, for a packet whose own span does not hold both."""
    from oblique.core import look

    sections = look.SectionHashes(fps)
    times = look.section_times(fps)
    with open_renderer(patch, audio=_GROOVE, **options) as renderer:
        for t, frame in zip(times, renderer.iter_frames(times, fps)):
            sections.add(t, frame)
    return sections


def _write_json(path: Path, data: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
