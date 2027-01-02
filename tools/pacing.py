#!/usr/bin/env python3
"""Find out what makes the frames of a show uneven: one window, one likely cause after another.

    python tools/pacing.py                      # Umbra at 1920x1080 for 5 minutes
    python tools/pacing.py --minutes 1          # a trial, too short to trust

It opens a show as ``oblique live`` does, with its sound, and goes through these parts by itself:

* normal: nothing else going on
* covered: another window over the whole picture, which goes black
* map: a second program follows the light path, as its page does, and gets every module's picture
* reloads: the patch file is touched every 8 seconds (its time, never its content)
* no vsync: swaps do not wait for the display
* silent: no sound is played, and no audio clock is followed
* normal again: tells whether the machine itself changed, for example by getting warm

Leave the window in front and the machine alone. The table it prints has, for each part, the frames a second,
the time between two frames, the share of late frames (over 1.5 frame periods) and what held those up. It also
says whether the first part keeps to the pacing limit; the exit status is 0 only if so, and 1 if not.
``frames.csv`` in the output folder has every frame.

A run says nothing about a show if the window was hidden outside the part ``covered``: it ends as NOT VALID, with exit
status 3. It stops at once if the screen is locked or off, or if the window is hidden, at the start (macOS only).

The times are those at which a swap returned to the program. When the light left the screen, only a camera can
tell.
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import os
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from statistics import median

import glfw

from oblique.core.bench import parse_size
from oblique.core.covered import is_covered, screen_fault
from oblique.core.errors import CliError, ObliqueError, format_error
from oblique.core.logger import configure_logging
from oblique.core.pacing import STEADY_P99, STEADY_RATE, FrameLimiter, is_steady, rate_and_p99

FPS = 60
SETTLE_SECONDS = 2.0  # after each change, not counted
RELOAD_SECONDS = 8.0
HIDDEN_SHARE = 0.01  # of a part's frames; with more, the run is not valid
NOT_VALID = 3  # exit status
PARTS = {"normal": 60, "covered": 45, "map": 45, "reloads": 45, "no vsync": 35, "silent": 35, "normal again": 35}
HELD_UP_BY = {
    "before_ms": "work before the frame",
    "step_ms": "drawing",
    "overslept_ms": "sleeping too long",
    "swap_ms": "the swap",
}


@dataclass(frozen=True)
class Frame:
    part: str
    seconds: float  # since the start
    interval_ms: float  # since the frame before was presented
    before_ms: float  # window events, control socket, reloads, hooks: all before the drawing
    step_ms: float  # drawing, as far as the processor takes part
    waited_ms: float  # as planned
    overslept_ms: float
    swap_ms: float
    gc_ms: float  # garbage collection, wherever it fell
    reload: bool
    covered: bool | None


@dataclass(frozen=True)
class Verdict:
    part: str
    frames: int
    fps: float
    p50_ms: float
    p99_ms: float
    longest_ms: float
    late: int
    late_share: float
    held_up_by: dict[str, int]
    longest_gc_ms: float
    covered_share: float | None
    steady: bool


def summarise(part: str, frames: Sequence[Frame]) -> Verdict:
    """The figures of the *frames* of one part, and what its late ones spent more time on than the others."""
    fps, p99 = rate_and_p99([frame.interval_ms / 1000 for frame in frames])
    late = [frame for frame in frames if frame.interval_ms > STEADY_P99 * 1000 / FPS]
    usual = {name: median(getattr(frame, name) for frame in frames) for name in HELD_UP_BY} if frames else {}
    reasons: Counter[str] = Counter()
    for frame in late:
        if frame.reload:
            reasons["a reload"] += 1
        elif frame.gc_ms > 5:
            reasons["garbage collection"] += 1
        else:
            reasons[HELD_UP_BY[max(usual, key=lambda name: getattr(frame, name) - usual[name])]] += 1
    seen = [frame.covered for frame in frames if frame.covered is not None]
    return Verdict(
        part=part,
        frames=len(frames),
        fps=round(fps, 2),
        p50_ms=round(median(frame.interval_ms for frame in frames), 2) if frames else 0.0,
        p99_ms=round(p99, 2),
        longest_ms=max((frame.interval_ms for frame in frames), default=0.0),
        late=len(late),
        late_share=round(len(late) / max(1, len(frames)), 4),
        held_up_by=dict(reasons.most_common()),
        longest_gc_ms=max((frame.gc_ms for frame in frames), default=0.0),
        covered_share=round(sum(seen) / len(seen), 3) if seen else None,
        steady=is_steady(fps, p99, FPS),
    )


def compare(verdicts: Sequence[Verdict]) -> list[str]:
    """What each part changed against the first, in words."""
    lines = []
    normal = verdicts[0]
    for part in verdicts[1:]:
        gain = min(part.fps, FPS) - min(normal.fps, FPS)  # above 60 it only ran without a display to wait for
        slower = gain < -1 or part.late_share > normal.late_share + 0.01
        faster = gain > 1 or part.late_share < normal.late_share - 0.01
        change = "WORSE than normal" if slower else "better than normal" if faster else "no clear difference"
        if part.part == "covered" and part.covered_share is not None and part.covered_share < 0.9:
            change = "says nothing: macOS did not count the window as covered"
        lines.append(f"{part.part}: {change}")
    return lines


def hidden_parts(verdicts: Sequence[Verdict]) -> list[str]:
    """The parts that say nothing as the window was hidden, with how much of each. Not the one that hides it."""
    hidden = [part for part in verdicts if part.part != "covered" and (part.covered_share or 0) > HIDDEN_SHARE]
    return [f"{part.part} ({part.covered_share:.0%})" for part in hidden]


class Trial:
    """Goes through the parts while the show runs, and writes down every frame."""

    def __init__(self, show, lengths: dict[str, float]) -> None:  # type: ignore[no-untyped-def]
        self.show = show
        self.frames: list[Frame] = []
        self.done = False
        self.hidden = False  # from the start, so it was stopped
        self.trouble: list[str] = []
        self._ends: list[tuple[str, float]] = []  # each part with the second it ends at
        total = 0.0
        for part, seconds in lengths.items():
            total += seconds
            self._ends.append((part, total))
        self._part = ""
        self._part_began = 0.0
        self._undo: Callable[[], None] = lambda: None
        self._started = self._presented = 0.0
        self._drawing_from = 0.0
        self._next_touch = 0.0
        self._reloading = False
        self._gc_began = self._gc_ms = 0.0
        self._cover: object = None

    @property
    def _seconds(self) -> float:
        return time.perf_counter() - self._started

    def before_frame(self, dt: float) -> None:
        """The show's last hook, when all else that comes before a frame is done."""
        if not self._started:
            self._started = time.perf_counter()
        now = self._seconds
        part = next((name for name, end in self._ends if now < end), None)
        if part == self._ends[0][0] and now >= SETTLE_SECONDS + 1 and self.frames and not self.hidden:
            self.hidden = all(frame.covered for frame in self.frames)
        if self.hidden:
            self.show.quit()
            return
        if part is None:
            self.done = True
            self.show.quit()
        elif part != self._part:
            self._undo()
            self._undo = lambda: None
            self._part, self._part_began = part, now
            self._next_touch = now + SETTLE_SECONDS
            print(f"{now:5.0f} s  {part}", flush=True)
            start = {
                "covered": self._cover_window,
                "map": self._follow_map,
                "no vsync": self._without_vsync,
                "silent": self._without_sound,
            }.get(part)
            if start is not None:
                start()
        if part == "reloads" and now >= self._next_touch:
            os.utime(self.show.loaded.file)  # its time only, never its content
            self._next_touch = now + RELOAD_SECONDS
        self._drawing_from = time.perf_counter()

    def after_frame(self, result) -> None:  # type: ignore[no-untyped-def]
        engine = self.show.engine
        limiter, interval = engine.limiter, engine.runner.intervals.last
        # The interval began when the frame before was presented.
        presented = time.perf_counter()
        before = self._drawing_from - self._presented
        self._presented = presented
        if interval and self._seconds - self._part_began >= SETTLE_SECONDS:
            times = interval, before, result.stats.frame_ms / 1000, limiter.waited, limiter.overslept, limiter.swapped
            spent = [round(seconds * 1000, 3) for seconds in (*times, self._gc_ms / 1000)]
            covered = is_covered(engine.window)
            self.frames.append(Frame(self._part, round(self._seconds, 3), *spent, self._reloading, covered))
        self._gc_ms, self._reloading = 0.0, False
        if result.error is not None:
            self.trouble.append(format_error(result.error))

    def reloaded(self, event) -> None:  # type: ignore[no-untyped-def]
        """For the reloader, which works before a frame."""
        if event.kind != "reload_started":
            self._reloading = True
        if event.error is not None:
            self.trouble.append(format_error(event.error))

    def collecting(self, phase: str, info: dict) -> None:
        """For ``gc.callbacks``."""
        if phase == "start":
            self._gc_began = time.perf_counter()
        else:
            self._gc_ms += (time.perf_counter() - self._gc_began) * 1000

    def close(self) -> None:
        """End the other program after an early end. The window is gone by then, so the rest needs nothing."""
        if self._part == "map":
            self._undo()

    # -- The parts -------------------------------------------------------------

    def _cover_window(self) -> None:
        window = self.show.engine.window
        left, top, right, bottom = glfw.get_window_frame_size(window)
        x, y = glfw.get_window_pos(window)
        width, height = glfw.get_window_size(window)
        glfw.default_window_hints()
        for hint, value in (
            (glfw.CLIENT_API, glfw.NO_API),
            (glfw.DECORATED, False),
            (glfw.FLOATING, True),
            (glfw.FOCUSED, False),
            (glfw.FOCUS_ON_SHOW, False),
        ):
            glfw.window_hint(hint, value)
        cover = glfw.create_window(width + left + right, height + top + bottom, "Cover", None, None)
        glfw.default_window_hints()
        if not cover:
            self.trouble.append("The window that was to cover the picture did not open.")
            return
        glfw.set_window_pos(cover, x - left, y - top)
        self._undo = lambda: glfw.destroy_window(cover)

    def _follow_map(self) -> None:
        page = subprocess.Popen([sys.executable, __file__, "--follow", str(os.getpid())])

        def leave() -> None:
            if page.poll() is not None:
                self.trouble.append("The program that follows the map ended early.")
            page.terminate()
            page.wait()

        self._undo = leave

    def _without_vsync(self) -> None:
        engine = self.show.engine
        glfw.swap_interval(0)
        engine.limiter = FrameLimiter(FPS, vsync=False)

        def back() -> None:
            glfw.swap_interval(1)
            engine._pace_for_display()

        self._undo = back

    def _without_sound(self) -> None:
        from oblique.core.playback import play

        runner = self.show.runner
        source = runner.source
        if source is None:
            return
        runner.playback.stop()
        self._undo = lambda: play(runner, source)


def follow(session: str) -> int:
    """Take the pictures of the light path as its page does, until the show ends or this is stopped."""
    from oblique.control.client import ControlClient

    with ControlClient.connect(session) as client:
        client.call("subscribe", events=["path.changed", "path.frame", "status"])
        for _ in client.events():
            pass
    return 0


def report(verdicts: Sequence[Verdict]) -> None:
    print(f"\n{'part':13}{'fps':>7}{'p50':>8}{'p99':>8}{'longest':>9}{'late':>14}   held up by")
    for part in verdicts:
        late = f"{part.late} ({part.late_share:.1%})"
        reasons = ", ".join(f"{reason} {count}" for reason, count in part.held_up_by.items())
        figures = f"{part.fps:7.1f}{part.p50_ms:8.2f}{part.p99_ms:8.2f}{part.longest_ms:9.1f}"
        print(f"{part.part:13}{figures}{late:>14}   {reasons}")
    print()
    for line in compare(verdicts):
        print(line)


def judge(verdicts: Sequence[Verdict], done: bool, hidden_from_start: bool) -> tuple[bool, bool, str]:
    """Whether the run is valid, whether it passes, and the line that says so."""
    if hidden_from_start:
        reason = "The window was hidden from the start, so the run was stopped. Is the screen locked or off?"
        return False, False, f"NOT VALID  {reason}"
    if hidden := hidden_parts(verdicts):
        reason = f"Something hid the window during {', '.join(hidden)}. Keep it in front and run it again."
        return False, False, f"NOT VALID  {reason}"
    passed = bool(verdicts) and verdicts[0].steady and done
    limit = f"at least {STEADY_RATE * FPS:g} fps and p99 under {STEADY_P99 * 1000 / FPS:g} ms"
    return True, passed, f"{'PASS' if passed else 'FAIL'}  normal part keeps to the proposed limit ({limit})"


def conclude(trial: Trial, args: argparse.Namespace, output: Path) -> int:
    """Write the files, print the results and return the exit status."""
    with (output / "frames.csv").open("w", newline="", encoding="utf-8") as file:
        rows = csv.DictWriter(file, [field.name for field in fields(Frame)])
        rows.writeheader()
        rows.writerows(asdict(frame) for frame in trial.frames)
    parts = {name: [frame for frame in trial.frames if frame.part == name] for name in PARTS}
    verdicts = [summarise(name, frames) for name, frames in parts.items() if frames]
    if not trial.done and not trial.hidden:
        trial.trouble.append("The run ended early.")
    if verdicts:
        report(verdicts)
    valid, passed, line = judge(verdicts, trial.done, trial.hidden)
    print(line)
    for message, count in Counter(trial.trouble).items():
        print(f"trouble ({count}x): {message}")
    (output / "summary.json").write_text(
        json.dumps(
            {
                "valid": valid,
                "pass": passed,
                "patch": args.patch,
                "size": args.size,
                "minutes": args.minutes,
                "parts": [asdict(verdict) for verdict in verdicts],
                "trouble": trial.trouble,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Results in {output}")
    if not valid:
        return NOT_VALID
    return 0 if passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patch", default="projects.umbra.patch", help="patch to run (default %(default)s)")
    parser.add_argument("--minutes", type=float, default=5.0, help="for all parts together (default %(default)g)")
    parser.add_argument("--size", default="1920x1080", help="WIDTHxHEIGHT of the window (default %(default)s)")
    parser.add_argument("--output", type=Path, help="folder for the results (default .oblique/pacing/<date-time>)")
    parser.add_argument("--follow", metavar="PID", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.follow:
        return follow(args.follow)
    shortest = min(PARTS.values()) / sum(PARTS.values()) * args.minutes * 60
    if not shortest > SETTLE_SECONDS + 1:
        parser.error("--minutes is too short for the seven parts; 0.5 is enough for a trial")

    if fault := screen_fault():
        print(f"NOT VALID  The screen is {fault}, so no frame would be seen. Nothing was run. Unlock it and try again.")
        return NOT_VALID

    from soak import loop_files  # beside this file

    from oblique.control.show import Show
    from oblique.core.oblique_engine import ObliqueEngine, startup_render_size

    sys.path.insert(0, os.getcwd())  # for patch modules of the working directory, as 'oblique' does
    configure_logging("WARNING", log_to_file=False)
    lengths = {part: weight / sum(PARTS.values()) * args.minutes * 60 for part, weight in PARTS.items()}
    output = args.output or Path(".oblique") / "pacing" / time.strftime("%Y%m%d-%H%M%S")
    output.mkdir(parents=True, exist_ok=True)
    try:
        width, height = parse_size(args.size)
        with Show(args.patch) as show:
            loaded = show.load(startup_render_size(width, height, None, 1, 1.0))
            loop_files(loaded.inputs)
            trial = Trial(show, lengths)
            # The features add their hooks when the window is there. Ours has to come after them.
            opened = show._open

            def open_then_watch(*options) -> None:  # type: ignore[no-untyped-def]
                opened(*options)
                show.on_frame(trial.before_frame)
                show.reloader.listeners.append(trial.reloaded)

            show._open = open_then_watch
            gc.callbacks.append(trial.collecting)
            engine = ObliqueEngine(loaded.patch, width, height, title="Oblique pacing", target_fps=FPS)
            try:
                show.run(engine, python=True, shaders=True, after_frame=trial.after_frame)
            except KeyboardInterrupt:
                pass  # reported as an early end
            finally:
                gc.callbacks.remove(trial.collecting)
                trial.close()
    except (CliError, ObliqueError) as exc:
        parser.error(format_error(exc) if isinstance(exc, ObliqueError) else str(exc))
    return conclude(trial, args, output)


if __name__ == "__main__":
    sys.exit(main())
