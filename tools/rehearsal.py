#!/usr/bin/env python3
"""Gate 4: attach to a running show and run the stage checklist in one sitting.

    python tools/rehearsal.py [--session PID] [--minutes 60]

It attaches with :class:`~oblique.control.client.ControlClient` (the show started last, or ``--session``),
asks ``stats.get`` every 10 seconds for ``--minutes`` and writes a row per answer to ``samples.csv`` in
the output folder, with the resident memory of the show's process (psutil) beside it. Item 2 of
``docs/stage-checklist.md`` is judged from those rows: no dropped frames since the start of the run,
and resident memory under 5% higher than at the baseline (minute 5 of a run of ten minutes or more,
else the 30-second sample; the same rule as ``tools/soak.py``).

The other nine items need a person and a Mac. On a terminal the script asks each one ``y``, ``n`` or
``s`` and takes an optional note. Without a terminal on standard input nothing is asked and each is
recorded as ``NOT RUN``: no answer is ever recorded as passed unless a person typed ``y``.

The results go to ``docs/gates/gate4.md`` (``--results`` changes it). The exit status is 0 when all ten
items pass, 1 when one fails, and 2 when none fails but one is not run, or the script could not start.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import platform
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TextIO

from oblique.control.client import ControlClient, Event
from oblique.core.errors import ObliqueError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = ROOT / "docs" / "gates" / "gate4.md"
DEFAULT_CHECKLIST = "docs/stage-checklist.md"

SAMPLE_SECONDS = 10.0
REQUIRED_MINUTES = 60.0
REQUIRED_SIZE = (1920, 1080)
MAX_GROWTH_PERCENT = 5.0
BASELINE_LONG_S = 300.0  # minute 5, for a run of ten minutes or more
BASELINE_SHORT_S = 30.0  # the 30-second sample, for a shorter run
LONG_RUN_S = 600.0

COLUMNS = (
    "elapsed_s",
    "wall_time",
    "frame",
    "t",
    "fps",
    "frame_ms_p50",
    "frame_ms_p99",
    "dropped",
    "draw_ms",
    "audio_lag_ms",
    "memory_peak_mb",
    "rss_mb",
    "audio_state",
    "audio_live",
    "av_offset_ms",
    "errors_seen",
)

PASS, FAIL, NOT_RUN = "PASS", "FAIL", "NOT RUN"


@dataclass(frozen=True)
class Item:
    number: int
    title: str
    owner: str  # the package that fixes a failure
    automatic: bool = False


# The titles are the headings of docs/stage-checklist.md, which a test keeps in step.
ITEMS = (
    Item(1, "Fullscreen on the second display, terminal on the laptop", "S1"),
    Item(2, "60 minutes at 1080p with 0 dropped frames and memory growth under 5%", "E1, E3 or E8", True),
    Item(3, "Sound-card input drives the picture, and the offset is calibrated", "S8"),
    Item(4, "Eight MIDI knobs learned, and still mapped after a restart", "S4"),
    Item(5, "Four presets recalled, two with a morph", "S5"),
    Item(6, "Three scenes reached by command and by MIDI note, with fades", "S6"),
    Item(7, "Ten live code edits, two of them deliberate errors, with no glitch on the output", "E1 or E8"),
    Item(8, "Blackout, freeze and panic from the output window", "S7"),
    Item(9, "Audio interface and MIDI controller unplugged and replugged", "S8"),
    Item(10, "The display stays awake", "S1"),
)


@dataclass(frozen=True)
class Sample:
    elapsed: float  # seconds since the run began
    rss_mb: float | None  # resident memory of the show's process
    dropped: int | None  # frames dropped since the show started (telemetry)


@dataclass
class Result:
    item: Item
    status: str
    evidence: list[str] = field(default_factory=list)


class Client(Protocol):
    """What the recorder needs of :class:`ControlClient`; tests give their own."""

    def call(self, method: str, /, **params: Any) -> Any: ...

    def events(self, timeout: float | None = None) -> Iterable[Event]: ...


# -- Pure logic: judged from the samples -------------------------------------------------------


def memory_growth(samples: Sequence[Sample], duration_s: float) -> float | None:
    """Percent by which resident memory grew from the baseline sample to the last one, or ``None``."""
    measured = [sample for sample in samples if sample.rss_mb is not None]
    if len(measured) < 2:
        return None
    wanted = BASELINE_LONG_S if duration_s >= LONG_RUN_S else BASELINE_SHORT_S
    baseline = next((sample for sample in measured if sample.elapsed >= wanted), measured[0])
    last = measured[-1]
    if baseline is last or not baseline.rss_mb:
        return None
    return (last.rss_mb - baseline.rss_mb) / baseline.rss_mb * 100.0


def dropped_frames(samples: Sequence[Sample]) -> int | None:
    """Frames dropped between the first and the last sample, or ``None`` when none was read."""
    counts = [sample.dropped for sample in samples if sample.dropped is not None]
    if not counts:
        return None
    return counts[-1] - counts[0]


def judge_long_run(
    samples: Sequence[Sample], *, duration_s: float, size: tuple[int, int] | None, connected: bool
) -> Result:
    """Item 2: FAIL on a measured fault, NOT RUN when the run is too short or too small, else PASS."""
    item = ITEMS[1]
    dropped = dropped_frames(samples)
    growth = memory_growth(samples, duration_s)
    minutes = duration_s / 60.0
    shown = "unknown size" if size is None else f"{size[0]}x{size[1]}"
    evidence = [f"Measured {minutes:.1f} min at {shown}, {len(samples)} samples of stats.get."]
    evidence.append(f"Dropped frames during the run: {'not read' if dropped is None else dropped}.")
    if growth is None:
        evidence.append("Memory growth: not measured (fewer than two samples of the process).")
    else:
        evidence.append(f"Memory growth from the baseline: {growth:+.2f}%.")
    problems = []
    if not connected:
        problems.append("the show stopped answering before the run ended")
    if dropped is None:
        problems.append("no dropped-frame count was read")
    elif dropped > 0:
        problems.append(f"{dropped} frames dropped")
    if growth is not None and growth >= MAX_GROWTH_PERCENT:
        problems.append(f"memory grew {growth:.2f}%")
    if problems:
        return Result(item, FAIL, evidence + ["Problems: " + "; ".join(problems) + "."])
    if minutes < REQUIRED_MINUTES or size != REQUIRED_SIZE or growth is None:
        needed = f"{REQUIRED_MINUTES:g} min at {REQUIRED_SIZE[0]}x{REQUIRED_SIZE[1]}"
        return Result(item, NOT_RUN, evidence + [f"Not the gate: the gate needs {needed}."])
    return Result(item, PASS, evidence)


def parse_answer(reply: str) -> str | None:
    """``PASS``, ``FAIL`` or ``NOT RUN`` for a typed ``y``, ``n`` or ``s``; ``None`` for anything else."""
    reply = reply.strip().lower()
    return {"y": PASS, "yes": PASS, "n": FAIL, "no": FAIL, "s": NOT_RUN, "skip": NOT_RUN}.get(reply)


def ask_manual(
    items: Sequence[Item],
    *,
    interactive: bool,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> dict[int, Result]:
    """Ask the manual items on a terminal. Without one, or when input ends, they are NOT RUN."""
    answers: dict[int, Result] = {}
    if not interactive:
        for item in items:
            reason = "Not asked: stdin is not a terminal. Run the rehearsal from a terminal to answer it."
            answers[item.number] = Result(item, NOT_RUN, [reason])
        return answers
    for position, item in enumerate(items):
        write(f"\n{item.number}. {item.title}")
        write(f"   How to check it: docs/stage-checklist.md, item {item.number}.")
        status: str | None = None
        try:
            while status is None:
                status = parse_answer(read("   Passed? [y]es / [n]o / [s]kip: "))
                if status is None:
                    write("   Answer y, n or s.")
            note = read("   Note (empty for none): ").strip()
        except EOFError:  # input ended: this item and the rest are not answered
            for left in items[position:]:
                answers[left.number] = Result(left, NOT_RUN, ["Not answered: input ended."])
            break
        answers[item.number] = Result(item, status, [f"Answer: {note}"] if note else [])
    return answers


# -- Recording: the calls and the rows ----------------------------------------------------------


def row_from_stats(stats: dict[str, Any], *, elapsed: float, rss_mb: float | None, errors: int) -> dict[str, Any]:
    """One CSV row from a ``stats.get`` answer."""
    telemetry = stats.get("telemetry") or {}
    audio = stats.get("audio") or {}
    row: dict[str, Any] = {
        "elapsed_s": round(elapsed, 2),
        "wall_time": dt.datetime.now().isoformat(timespec="seconds"),
        "frame": telemetry.get("frame"),
        "t": telemetry.get("t"),
        "fps": telemetry.get("fps"),
        "frame_ms_p50": telemetry.get("frame_ms_p50"),
        "frame_ms_p99": telemetry.get("frame_ms_p99"),
        "dropped": telemetry.get("dropped"),
        "draw_ms": telemetry.get("draw_ms"),
        "audio_lag_ms": telemetry.get("audio_lag_ms"),
        "memory_peak_mb": telemetry.get("memory_peak_mb"),
        "rss_mb": None if rss_mb is None else round(rss_mb, 2),
        "audio_state": audio.get("state"),
        "audio_live": audio.get("live"),
        "av_offset_ms": audio.get("av_offset_ms"),
        "errors_seen": errors,
    }
    return {column: row[column] for column in COLUMNS}


def sample_dropped(stats: dict[str, Any]) -> int | None:
    value = (stats.get("telemetry") or {}).get("dropped")
    return value if isinstance(value, int) else None


class Recorder:
    """Asks a show for its stats every interval, writes a CSV row for each answer, and notes its events."""

    def __init__(
        self,
        client: Client,
        pid: int | None,
        writer: Any | None = None,
        *,
        rss: Callable[[int], float | None] = lambda pid: None,
    ) -> None:
        self.client = client
        self.pid = pid
        self.writer = writer
        self.rss = rss
        self.samples: list[Sample] = []
        self.rows: list[dict[str, Any]] = []
        self.errors = 0
        self.reloads = {"ok": 0, "failed": 0}
        self.changes: list[str] = []  # status changes, in order, with their elapsed time
        self.connected = True
        self.stop_reason: str | None = None
        self.last_stats: dict[str, Any] | None = None
        self.elapsed = 0.0

    def sample(self, elapsed: float) -> None:
        """Ask for the stats now. A failed call ends the recording and is kept as the reason."""
        self.elapsed = elapsed
        self.drain_events(elapsed)
        try:
            stats = self.client.call("stats.get")
        except ObliqueError as exc:
            self.connected = False
            self.stop_reason = f"stats.get failed at {elapsed:.0f} s: {exc.code}"
            return
        rss = self.rss(self.pid) if self.pid is not None else None
        self.last_stats = stats
        self.samples.append(Sample(elapsed, rss, sample_dropped(stats)))
        row = row_from_stats(stats, elapsed=elapsed, rss_mb=rss, errors=self.errors)
        self.rows.append(row)
        if self.writer is not None:
            self.writer.writerow(row)

    def drain_events(self, elapsed: float) -> None:
        for event in self.client.events(timeout=0):
            self.note_event(event, elapsed)

    def note_event(self, event: Event, elapsed: float) -> None:
        if event.name == "error":
            self.errors += 1
        elif event.name == "status":
            if "reload" in event.data and isinstance(event.data["reload"], dict):
                state = event.data["reload"].get("state")
                if state in self.reloads:
                    self.reloads[state] += 1
            for entry in ("audio", "midi", "display"):
                if entry in event.data:
                    state = event.data[entry]
                    if isinstance(state, dict):
                        state = state.get("state", state.get("display"))
                    self.changes.append(f"{entry} {state} at {elapsed:.0f} s")

    def run(
        self,
        seconds: float,
        *,
        interval: float = SAMPLE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Sample at 0, *interval*, 2 × *interval*, … and at *seconds*, stopping early if the show is gone."""
        start = clock()
        next_at = 0.0
        while True:
            elapsed = clock() - start
            final = elapsed >= seconds
            if final or elapsed >= next_at:
                self.sample(elapsed)
                if not self.connected:
                    return
                next_at += interval
            if final:
                return
            sleep(max(0.01, min(0.25, next_at - elapsed)))


# -- Process: the file, the results and the command ---------------------------------------------


def rss_mb(pid: int) -> float | None:
    """Resident memory of process *pid* in megabytes, or ``None`` when psutil cannot read it."""
    import psutil  # a development dependency, checked in main

    try:
        return psutil.Process(pid).memory_info().rss / (1024 * 1024)
    except (psutil.Error, OSError):
        return None


def summarise_calls(client: Client) -> dict[str, Any]:
    """What the end of the run reads from the show, for the evidence of items 4 to 6."""
    facts: dict[str, Any] = {}
    for method, key in (("midi.list", "midi"), ("preset.list", "presets"), ("scene.list", "scenes")):
        try:
            facts[key] = client.call(method)
        except ObliqueError as exc:
            facts[key] = f"not read ({exc.code})"
    return facts


def evidence_for(recorder: Recorder, facts: dict[str, Any]) -> dict[int, list[str]]:
    """The automatic evidence for the manual items, from the end of the run."""
    evidence: dict[int, list[str]] = {number: [] for number in range(1, 11)}
    audio = (recorder.last_stats or {}).get("audio") or {}
    if audio:
        evidence[3].append(
            f"At the end: audio {audio.get('state')}, live {audio.get('live')}, "
            f"offset {audio.get('av_offset_ms')} ms, source {audio.get('source')}."
        )
    midi = facts.get("midi")
    if isinstance(midi, dict):
        learned = [mapping for mapping in midi.get("mappings", []) if mapping.get("source") == "file"]
        evidence[4].append(f"At the end: {len(learned)} learned mappings in midi.json (midi.list).")
    else:
        evidence[4].append(f"At the end: midi.list {midi}.")
    presets = facts.get("presets")
    if isinstance(presets, list):
        evidence[5].append(f"At the end: {len(presets)} preset(s) for this patch (preset.list).")
    else:
        evidence[5].append(f"At the end: preset.list {presets}.")
    scenes = facts.get("scenes")
    if isinstance(scenes, list):
        evidence[6].append(f"At the end: {len(scenes)} scenes (scene.list).")
    else:
        evidence[6].append(f"At the end: scene.list {scenes}.")
    evidence[7].append(
        f"Error events seen during the run: {recorder.errors}; reloads ok {recorder.reloads['ok']}, "
        f"failed {recorder.reloads['failed']}."
    )
    if recorder.changes:
        evidence[1].append("Status changes seen: " + "; ".join(recorder.changes) + ".")
        evidence[9].append("Status changes seen: " + "; ".join(recorder.changes) + ".")
    else:
        evidence[9].append("No audio, MIDI or display change was seen during the run.")
    return evidence


def render_results(
    results: Sequence[Result],
    *,
    facts: dict[str, Any],
    started: str,
    duration_s: float,
    interactive: bool,
    csv_path: Path,
    hello: dict[str, Any],
    stop_reason: str | None,
) -> str:
    """The Markdown of docs/gates/gate4.md."""
    failed = [result for result in results if result.status == FAIL]
    not_run = [result for result in results if result.status == NOT_RUN]
    if failed:
        verdict = f"**Gate 4 fails.** Failing: {', '.join(str(result.item.number) for result in failed)}."
        verdict += " Each one goes to the package that owns it, in the table."
    elif not_run:
        verdict = (
            f"**Gate 4 is not passed:** {len(not_run)} item(s) not run "
            f"({', '.join(str(result.item.number) for result in not_run)}). Nothing here is recorded as passed "
            "that was not measured or answered at a terminal."
        )
    else:
        verdict = "**Gate 4 passes:** all ten items pass."
    size = hello.get("size")
    shown = f"{size[0]}x{size[1]}" if isinstance(size, list) and len(size) == 2 else "unknown"
    lines = [
        "# Gate 4: Stage rehearsal",
        "",
        "> A 60-minute rehearsal on the Mac with a sound card and a MIDI controller passes the checklist in",
        "> [docs/stage-checklist.md](../stage-checklist.md).",
        "",
        verdict,
        "",
        "## Run",
        "",
        f"- Started: {started} on {platform.system()} {platform.machine()}, Python {platform.python_version()}",
        f"- Show: process {hello.get('pid')}, patch {hello.get('patch')}, {shown} at {hello.get('fps')} fps",
        f"- Measured: {duration_s / 60:.1f} min (the gate needs {REQUIRED_MINUTES:g} min at 1920x1080)",
        f"- Manual items: {'answered at a terminal' if interactive else 'not asked, stdin is not a terminal'}",
        f"- Samples: `{csv_path}`",
    ]
    if stop_reason:
        lines.append(f"- The run ended early: {stop_reason}")
    lines += [
        "",
        "## Results",
        "",
        "| # | Item | Owner | Result | Evidence and notes |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        evidence = " ".join(part.replace("|", "\\|") for part in result.evidence) or "-"
        title = result.item.title.replace("|", "\\|")
        lines.append(f"| {result.item.number} | {title} | {result.item.owner} | {result.status} | {evidence} |")
    lines += [
        "",
        "PASS means measured by the script, or a person typed `y` at a terminal. NOT RUN means it was not",
        "measured or not answered. FAIL goes to the owner in the table.",
        "",
    ]
    return "\n".join(lines)


def build_results(
    recorder: Recorder,
    *,
    duration_s: float,
    size: tuple[int, int] | None,
    facts: dict[str, Any],
    answers: dict[int, Result],
) -> list[Result]:
    """All ten items in order: item 2 from the samples, the rest from a person or NOT RUN."""
    evidence = evidence_for(recorder, facts)
    results: list[Result] = []
    for item in ITEMS:
        if item.automatic:
            result = judge_long_run(recorder.samples, duration_s=duration_s, size=size, connected=recorder.connected)
            if recorder.stop_reason:
                result.evidence.append(recorder.stop_reason + ".")
            results.append(result)
            continue
        answer = answers[item.number]
        results.append(Result(item, answer.status, answer.evidence + evidence.get(item.number, [])))
    return results


def _size_of(hello: dict[str, Any]) -> tuple[int, int] | None:
    size = hello.get("size")
    if isinstance(size, list) and len(size) == 2 and all(isinstance(value, int) for value in size):
        return int(size[0]), int(size[1])
    return None


def write_csv_header(path: Path) -> tuple[TextIO, Any]:
    handle = path.open("w", newline="", encoding="utf-8")
    writer = csv.DictWriter(handle, fieldnames=COLUMNS)
    writer.writeheader()
    return handle, writer


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Gate 4 stage checklist against a running show.")
    parser.add_argument("--session", default=None, help="Process id of the show (default: the one started last)")
    parser.add_argument("--minutes", type=float, default=REQUIRED_MINUTES, help="Length of the run (default: 60)")
    parser.add_argument("--interval", type=float, default=SAMPLE_SECONDS, help="Seconds between samples (default: 10)")
    parser.add_argument(
        "--output-dir", type=Path, default=None, help="Where samples.csv goes (default: .oblique/rehearsal/<time>)"
    )
    parser.add_argument(
        "--results", type=Path, default=DEFAULT_RESULTS, help="The results file (default: docs/gates/gate4.md)"
    )
    args = parser.parse_args(argv)
    if args.minutes <= 0 or args.interval <= 0:
        parser.error("--minutes and --interval must be above zero")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        import psutil  # noqa: F401  (checked here so that a missing package fails before the run)
    except ImportError:
        print("psutil is needed: pip install -e '.[dev]'", file=sys.stderr)
        return 2
    try:
        client = ControlClient.connect(args.session, timeout=5.0)
    except ObliqueError as exc:
        print(f"error[{exc.code}]: {exc}", file=sys.stderr)
        return 2
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = args.output_dir or ROOT / ".oblique" / "rehearsal" / stamp
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / "samples.csv"
    interactive = sys.stdin.isatty()
    seconds = args.minutes * 60.0
    print(f"Attached to show {client.session.pid} ({client.session.patch}). The run takes {args.minutes:g} min.")
    print("Do these before or during the run (docs/stage-checklist.md says which), and answer them at the end:")
    for item in ITEMS:
        if not item.automatic:
            print(f"  {item.number}. {item.title}")
    handle, writer = write_csv_header(csv_path)
    started = dt.datetime.now().isoformat(timespec="seconds")
    recorder = Recorder(client, client.session.pid, writer, rss=rss_mb)
    begun = time.monotonic()
    hello: dict[str, Any] = {}
    facts: dict[str, Any] = {}
    try:
        with client:
            hello = client.call("hello")
            client.call("subscribe", events=["status", "error"])
            recorder.run(seconds, interval=args.interval)
            facts = summarise_calls(client) if recorder.connected else {}  # while the connection is open
    except KeyboardInterrupt:
        recorder.stop_reason = recorder.stop_reason or "interrupted by the user"
        facts = {}
    except ObliqueError as exc:  # hello or subscribe failed before the run began
        recorder.connected = False
        recorder.stop_reason = recorder.stop_reason or f"the show did not answer: {exc.code}"
        facts = {}
    finally:
        handle.close()
    duration = time.monotonic() - begun
    size = _size_of(hello)
    answers = ask_manual([item for item in ITEMS if not item.automatic], interactive=interactive)
    results = build_results(recorder, duration_s=duration, size=size, facts=facts, answers=answers)
    text = render_results(
        results,
        facts=facts,
        started=started,
        duration_s=duration,
        interactive=interactive,
        csv_path=csv_path,
        hello=hello,
        stop_reason=recorder.stop_reason,
    )
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(text, encoding="utf-8")
    print(f"Wrote {csv_path} and {args.results}.")
    if any(result.status == FAIL for result in results):
        return 1
    return 0 if all(result.status == PASS for result in results) else 2


if __name__ == "__main__":
    sys.exit(main())
