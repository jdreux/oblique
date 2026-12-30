"""``oblique critique``: the evidence and the scale to judge how a patch looks, and a store for the verdict.

No model is called here: the agent that asked for the packet looks at its images and is the judge.
:mod:`oblique.toolkit.judge` asks a model instead.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import secrets
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from oblique.core.errors import ObliqueError
from oblique.core.paths import bundled_doc
from oblique.toolkit.registry import tool
from oblique.toolkit.results import ImagePath, Result
from oblique.toolkit.session import open_renderer, output_folder, session

if TYPE_CHECKING:
    from oblique.core.look import HardCheck, SectionHashes

RUBRIC = "look/rubric.md"  # under docs/
CRITIQUES = Path(".oblique/critiques")
CRITERIA = ("composition", "tonal_range", "colour", "motion", "music", "finish")
GOOD = 3.5  # the mean, with no criterion under FLOOR
EXCELLENT = 4.3
FLOOR = 3

COLUMNS, ROWS = 6, 4
CELL_WIDTH = 256
BURST_COLUMNS = 4  # a burst is two rows of four, so that a cell is large enough to see the finish
BURST_CELL_WIDTH = 384
SILENT_SECONDS = 48.0  # judged of a patch without audio: a cell every two seconds
_GROOVE = "test:groove"
_NOT_JUDGED = "\n## Worked examples"  # the rubric from here on would tell a judge the answer

Rating = Literal["excellent", "good", "not good"]

VERDICT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "object",
            "description": "One score from 1 to 5 for each criterion of the rubric.",
            "properties": {name: {"type": "integer", "enum": [1, 2, 3, 4, 5]} for name in CRITERIA},
            "required": list(CRITERIA),
            "additionalProperties": False,
        },
        "overall": {"type": "string", "description": "What the picture is and how well it works, in 1 to 3 sentences."},
        "top_fixes": {
            "type": "array",
            "description": "The changes that would help most, at most 3, the most important first.",
            "items": {
                "type": "object",
                "properties": {
                    "criterion": {"type": "string", "enum": list(CRITERIA)},
                    "observation": {"type": "string", "description": "What is seen, and in which cell or burst."},
                    "change": {"type": "string", "description": "What to change in the patch."},
                },
                "required": ["criterion", "observation", "change"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scores", "overall", "top_fixes"],
    "additionalProperties": False,
}


@dataclass
class CritiquePacket(Result):
    """What a judge needs to score a patch. ``packet.json`` holds the same."""

    patch: str
    patch_hash: str
    audio: str  # the audio source used; "none" for a patch without sound
    start: float
    duration: float
    values: dict[str, float]  # set for the run with set and params
    sheet_path: ImagePath
    burst_paths: list[ImagePath]  # two bursts of 8 consecutive frames, from kicks where there are any
    packet_path: str
    hard_checks: list[HardCheck]
    metrics: dict[str, Any]
    rubric: str
    verdict_schema: dict[str, Any]

    def summary(self) -> str:
        width = max(len(check.code) for check in self.hard_checks)
        lines = [f"Look at {self.sheet_path}", *(f"Look at {path}" for path in self.burst_paths)]
        for check in self.hard_checks:
            value = "" if check.value is None else f"{check.value:g} ({check.rule}): "
            status = check.status.replace("_", " ")
            lines.append(f"{status:<14}  {check.code:<{width}}  {value}{check.detail}")
        lines.append(f"Wrote {self.packet_path}")
        lines.append(f"Score it by {RUBRIC}, then store the verdict with --record verdict.json")
        return "\n".join(lines)


@dataclass
class CritiqueRecord(Result):
    """A stored verdict."""

    path: str
    patch: str
    patch_hash: str
    values: dict[str, float]
    verdict: dict[str, Any]
    mean: float
    rating: Rating

    def summary(self) -> str:
        scores = ", ".join(f"{name} {score}" for name, score in self.verdict["scores"].items())
        return f"mean {self.mean:.2f}, {self.rating} ({scores})\nWrote {self.path}"


@tool(
    "critique",
    "Gather the images, checks and rubric to judge how a patch looks.",
    cli="critique",
    holds=lambda given: COLUMNS * ROWS + 16,  # two bursts of 8
)
def critique(
    *,
    patch: str,
    record: str | None = None,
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
) -> CritiquePacket | CritiqueRecord:
    """Render the patch once and return a contact sheet, two bursts, numeric checks, the rubric and a verdict schema.

    No model is called: whoever asked looks at the images and scores them by the rubric. With record
    nothing is rendered: the verdict in that file is checked and stored for this patch.

    Args:
        record: Path of a JSON verdict on this patch, to check and store under .oblique/critiques/.
        start: Time of the first frame judged, in seconds.
        duration: Seconds judged. By default the rest of the audio, at most 60, or 48 without audio.
        warmup: Seconds rendered before start, so trails and analysis are settled. 0 turns it off.
    """
    from oblique.core.param_store import merge_values

    values = merge_values(set, params)
    if record is not None:
        return _record(patch, record, values)
    if fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"fps must be > 0, got {fps}.")
    if duration is not None and not duration > 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be > 0, got {duration}.")
    if not start >= 0:
        raise ObliqueError("USAGE_ERROR", f"start must be >= 0, got {start}.")
    rubric = read_rubric()
    options = {"width": width, "height": height, "seed": seed, "set": set, "params": params}
    with session():
        return _packet(patch, rubric, start, duration, fps, audio, warmup, values, options, out_dir)


def _packet(
    patch: str,
    rubric: str,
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
        patch_hash=patch_hash(patch),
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
        rubric=rubric,
        verdict_schema=VERDICT_SCHEMA,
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


# -- rubric and verdict -------------------------------------------------------


def read_rubric() -> str:
    """The rubric without its worked examples, so that the judge of one of those is not told the answer."""
    path = bundled_doc(RUBRIC)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        hint = "Install Oblique again: the file belongs to it."
        raise ObliqueError("IO_ERROR", f"Cannot read the rubric '{path}': {exc.strerror}.", hint) from exc
    return text.partition(_NOT_JUDGED)[0].rstrip() + "\n"


def check_verdict(verdict: Any) -> dict[str, Any]:
    """*verdict* if it follows :data:`VERDICT_SCHEMA`, else ``VERDICT_INVALID`` listing every problem."""
    problems = _problems(verdict, VERDICT_SCHEMA, "verdict")
    if problems:
        hint = f"Give an object with scores ({', '.join(CRITERIA)}: whole numbers 1 to 5), overall and top_fixes."
        message = f"The verdict is not valid: {'; '.join(problems)}."
        raise ObliqueError("VERDICT_INVALID", message, hint, details={"problems": problems})
    return verdict


def _problems(value: Any, schema: dict[str, Any], where: str) -> list[str]:
    """What is wrong with *value*, for the parts of JSON Schema that the verdict uses."""
    kind = {"object": dict, "array": list, "string": str, "integer": int}[schema["type"]]
    if not isinstance(value, kind) or isinstance(value, bool):
        return [f"{where} is not of type {schema['type']}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where} is {value!r}, not one of {', '.join(map(str, schema['enum']))}"]
    if kind is str and not value.strip():
        return [f"{where} is empty"]
    if kind is list:
        return [p for index, item in enumerate(value) for p in _problems(item, schema["items"], f"{where}[{index}]")]
    if kind is not dict:
        return []
    known = schema["properties"]
    found = [f"{where}.{name} is missing" for name in schema["required"] if name not in value]
    found += [f"{where}.{name} is not known" for name in value if name not in known]
    return found + [
        p for name in value if name in known for p in _problems(value[name], known[name], f"{where}.{name}")
    ]


def rate(verdict: dict[str, Any]) -> tuple[float, Rating]:
    """The mean score of a valid verdict, and what the rubric calls it."""
    scores = list(verdict["scores"].values())
    mean = statistics.fmean(scores)
    if mean < GOOD or min(scores) < FLOOR:
        return mean, "not good"
    return mean, "excellent" if mean >= EXCELLENT else "good"


def median_verdict(verdicts: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The median score of each criterion, with the words of the verdict whose scores are nearest to that.

    Of an even number of verdicts it takes the lower of the two middle scores. The verdicts can come
    from anywhere, such as three agents that each looked at one packet.
    """
    if not verdicts:
        raise ObliqueError("USAGE_ERROR", "There is no verdict to take the median of.")
    for verdict in verdicts:
        check_verdict(verdict)
    scores = {name: statistics.median_low([verdict["scores"][name] for verdict in verdicts]) for name in CRITERIA}

    def distance(verdict: dict[str, Any]) -> int:
        return sum(abs(verdict["scores"][name] - scores[name]) for name in CRITERIA)

    nearest = min(verdicts, key=distance)
    return {"scores": scores, "overall": nearest["overall"], "top_fixes": nearest["top_fixes"]}


def _record(patch: str, record: str, values: dict[str, float]) -> CritiqueRecord:
    try:
        verdict = json.loads(Path(record).expanduser().read_text(encoding="utf-8"))
    except OSError as exc:
        raise ObliqueError("IO_ERROR", f"Cannot read '{record}': {exc.strerror}.", "Give the verdict's path.") from exc
    except ValueError as exc:
        raise ObliqueError("VERDICT_INVALID", f"'{record}' is not JSON: {exc}", "Fix the file.") from exc
    check_verdict(verdict)
    digest = patch_hash(patch)
    mean, rating = rate(verdict)
    now = datetime.now(UTC)
    folder = output_folder("critique", str(CRITIQUES))
    path = folder / f"{digest[:12]}-{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}.json"
    result = CritiqueRecord(str(path), patch, digest, values, verdict, round(mean, 3), rating)
    _write_json(path, {**result.to_dict(), "recorded_at": now.isoformat(timespec="seconds")})
    return result


def patch_hash(patch: str) -> str:
    """SHA-256 of the patch's file, and of the source and shaders of the modules it builds that are not Oblique's.

    Other Python files that the patch imports do not count.
    """
    from oblique.core.param_store import ParamStore
    from oblique.core.patch_loader import load_patch, unload_patch
    from oblique.core.paths import package_root, resolve_asset_path
    from oblique.core.shader_preprocessor import preprocess_shader
    from oblique.inputs.audio.sources import override

    unload_patch(patch)
    # Silence instead of the patch's audio, so that no sound card or track is needed.
    with ParamStore().rebuild(), override("test:silence"):
        loaded = load_patch(patch, 480, 270)
    used = {inspect.getfile(type(module)) for module in loaded.modules}
    for shader in {module.frag_shader_path for module in loaded.modules}:
        used.update(preprocess_shader(str(resolve_asset_path(shader))).files)
    own = {path for path in (Path(file).resolve() for file in used) if not path.is_relative_to(package_root())}
    contents = sorted(path.read_bytes() for path in own | {loaded.file})
    return hashlib.sha256(b"".join(hashlib.sha256(content).digest() for content in contents)).hexdigest()


def _write_json(path: Path, data: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
