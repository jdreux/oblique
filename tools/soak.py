#!/usr/bin/env python3
"""Run a patch for a long time and check that the engine neither leaks nor fails.

With a window it runs what a show runs: the engine, playback and, with ``--reload-every``, the hot
reload of ``oblique live``. With ``--headless`` a live-mode runner draws off screen in real time,
without sound. A file the patch plays is repeated for as long as the run lasts.

Every 10 seconds, and at the end, a row goes to ``samples.csv`` in the output folder. ``summary.json``
there says pass or fail for each rule, and the exit status is 0 only if all pass:

* memory: resident memory grows by under 5% from minute 5 to the end. In a run under 10 minutes,
  from the 30-second sample.
* targets: the render targets alive never exceed the most seen in the first minute. In a run under
  70 seconds, the most seen in the first 30 seconds. Fewer is fine: idle ones are released.
* errors: none. Counted are frames on which the patch failed, exceptions from the engine, failed
  reloads, sound that stops and a run that ends early.
* pacing, with a window on a graphics card: in every stretch between two rows the show holds 59 of 60 frames
  a second, and the 99th percentile of the time between frames stays under 1.5 frame periods (25 ms). The limit
  is a proposal (docs/gates/gate3.md). The first row, and frames that a reload held up, do not count.
* reloads, with ``--reload-every``: every touch of the patch file is followed by a good reload.

Needs psutil (``pip install -e '.[dev]'``).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np

from oblique.core import renderer
from oblique.core.bench import parse_size
from oblique.core.covered import is_covered
from oblique.core.errors import CliError, ObliqueError, format_error
from oblique.core.logger import configure_logging
from oblique.core.pacing import STEADY_P99, STEADY_RATE, is_steady, rate_and_p99
from oblique.core.param_store import ParamStore, use_store
from oblique.core.patch_loader import LoadedPatch, load_patch, stop_inputs
from oblique.core.reload import Reloader, ReloadEvent, default_roots
from oblique.core.runner import FrameRunner, LiveClock, StepResult
from oblique.inputs.audio.core.source_audio_input import SourceAudioInput
from oblique.inputs.audio.sources import FileSource
from oblique.inputs.audio.timeline import ArrayTimeline
from oblique.inputs.base_input import BaseInput

SAMPLE_SECONDS = 10.0
MEMORY_GROWTH_LIMIT = 0.05
FPS = 60
_SETTLE_SECONDS = 2.0  # no touch this close to the end: its reload would not be seen


class LoopedTimeline(ArrayTimeline):
    """An :class:`ArrayTimeline` whose audio starts over each time it ends."""

    def slice(self, start: int, stop: int) -> np.ndarray:
        out = np.zeros((max(0, stop - start), self.channels), dtype=np.float32)
        first = max(start, 0)
        if first < stop:
            out[first - start :] = self.data.take(np.arange(first, stop), axis=0, mode="wrap")
        return out


def loop_files(inputs: Sequence[BaseInput]) -> None:
    """Make the files that *inputs* play repeat for ever. Call it before they are played."""
    for item in inputs:
        if not (isinstance(item, SourceAudioInput) and isinstance(item.source, FileSource)):
            continue
        timeline = item.source.timeline
        if len(timeline.data) == 0:
            continue
        if not isinstance(timeline, LoopedTimeline):
            item.source.timeline = LoopedTimeline(timeline.data, timeline.samplerate)
        item.ends_with_source = False


@dataclass(frozen=True)
class Sample:
    seconds: float
    rss_bytes: int
    targets_alive: int
    target_bytes: int
    gl_objects_created: int
    frames: int
    interval_p99_ms: float  # between presented frames, over the last 600
    render_p99_ms: float  # one step, over the frames since the sample before; headless: GPU included
    errors: int
    reloads_ok: int
    reloads_failed: int
    # Of the frames since the sample before, without those that a reload held up
    fps: float = 0.0
    p99_ms: float = 0.0  # between two presented frames
    longest_ms: float = 0.0
    reload_ms: float = 0.0  # the longest interval with a reload in it
    covered: int = 0  # frames while nothing of the window could be seen (macOS)


@dataclass(frozen=True)
class Rule:
    passed: bool
    detail: str


def judge(
    samples: Sequence[Sample],
    seconds: float,
    errors: int,
    touches: int | None,
    reloads_ok: int,
    reloads_failed: int,
    paced: bool = False,
) -> dict[str, Rule]:
    """The rules, for a run that was meant to last *seconds*. *touches* is None without ``--reload-every``.

    *paced* says that the frames went to a display, so that their pacing can be judged.
    """
    rules = {
        "memory": _judge_memory(samples, 300.0 if seconds >= 600 else 30.0),
        "targets": _judge_targets(samples, 60.0 if seconds >= 70 else 30.0),
        "errors": Rule(errors == 0, f"{errors} errors"),
    }
    if paced:
        rules["pacing"] = _judge_pacing(samples)
    if touches is not None:
        passed = touches > 0 and reloads_ok >= touches and reloads_failed == 0
        rules["reloads"] = Rule(passed, f"{touches} touches, {reloads_ok} reloads, {reloads_failed} failed")
    return rules


def _split(samples: Sequence[Sample], at: float) -> tuple[list[Sample], list[Sample]]:
    """The samples up to the first one taken at or after *at* seconds, and those after it."""
    cut = next((i + 1 for i, sample in enumerate(samples) if sample.seconds >= at), len(samples))
    return list(samples[:cut]), list(samples[cut:])


def _judge_memory(samples: Sequence[Sample], baseline_at: float) -> Rule:
    before, after = _split(samples, baseline_at)
    if not after:
        return Rule(False, f"no sample after the one at {baseline_at:g} s")
    base, end = before[-1], after[-1]
    growth = (end.rss_bytes - base.rss_bytes) / base.rss_bytes
    detail = (
        f"{base.rss_bytes / 1e6:.1f} MB at {base.seconds:.0f} s, {end.rss_bytes / 1e6:.1f} MB at {end.seconds:.0f} s: "
        f"{growth:+.2%} (limit +{MEMORY_GROWTH_LIMIT:.0%})"
    )
    return Rule(growth < MEMORY_GROWTH_LIMIT, detail)


def _judge_targets(samples: Sequence[Sample], baseline_at: float) -> Rule:
    before, after = _split(samples, baseline_at)
    if not after:
        return Rule(False, f"no sample after the one at {baseline_at:g} s")
    peak = max(sample.targets_alive for sample in before)
    later = max(sample.targets_alive for sample in after)
    return Rule(later <= peak, f"at most {peak} up to {before[-1].seconds:.0f} s, at most {later} after")


def _judge_pacing(samples: Sequence[Sample]) -> Rule:
    # The first holds the start. In a short rest at the end one late frame would be the 99th percentile.
    judged = [b for a, b in zip(samples, samples[1:]) if b.seconds - a.seconds >= SAMPLE_SECONDS / 2]
    if not judged:
        return Rule(False, "no sample after the first")
    uneven = [sample for sample in judged if not is_steady(sample.fps, sample.p99_ms, FPS)]
    detail = (
        f"slowest stretch {min(sample.fps for sample in judged):.1f} fps (limit {STEADY_RATE * FPS:g}), "
        f"worst p99 {max(sample.p99_ms for sample in judged):.1f} ms (limit {STEADY_P99 * 1000 / FPS:g})"
    )
    if uneven:
        times = ", ".join(f"{sample.seconds:.0f}" for sample in uneven[:5])
        more = ", ..." if len(uneven) > 5 else ""
        detail += f"; {len(uneven)} of {len(judged)} stretches uneven, ending at {times}{more} s"
    if covered := sum(sample.covered for sample in judged):
        detail += f"; the window was hidden for {covered} frames"
        if covered > 0.01 * (judged[-1].frames - samples[0].frames):
            return Rule(False, f"{detail}, so this does not count: keep it in front and run it again")
    return Rule(not uneven, detail)


class Soak:
    """The work around the frames of a run: reloading, sampling and telling when the time is up."""

    def __init__(
        self, loaded: LoadedPatch, seconds: float, reload_every: float | None, output: Path, *, sound: bool
    ) -> None:
        self.loaded = loaded
        self.seconds = seconds
        self.reload_every = reload_every
        self.sound = sound
        self.samples: list[Sample] = []
        self.errors = 0
        self.messages: dict[str, int] = {}  # each distinct error, with how often it came
        self.touches = 0
        self.reloads_ok = 0
        self.reloads_failed = 0
        self.frames = 0
        self.done = False  # the whole time has passed
        self.renderer_name = ""
        self.size = (0, 0)
        self.runner: FrameRunner | None = None
        self.reloader: Reloader | None = None
        self._started = 0.0
        self._next_sample = SAMPLE_SECONDS
        self._next_touch = reload_every
        self._render_ms: list[float] = []
        self._interval_p99 = 0.0
        self._intervals: list[float] = []  # seconds, since the last sample
        self._held_up = 0.0  # seconds, the longest interval with a reload in it
        self._reloading = False  # in this frame
        self._covered = 0
        self.window: object = None  # set by run_window
        self._silent = False
        import psutil

        self._process = psutil.Process()
        output.mkdir(parents=True, exist_ok=True)
        self.output = output
        self._csv_file = (output / "samples.csv").open("w", newline="", encoding="utf-8")
        self._csv = csv.DictWriter(self._csv_file, [field.name for field in fields(Sample)])
        self._csv.writeheader()

    @property
    def elapsed(self) -> float:
        """Seconds since the first frame."""
        return time.perf_counter() - self._started

    def before_frame(self, runner: FrameRunner) -> bool:
        """Do what is due before a frame. False once the time is up: draw no more."""
        if self.runner is None:
            self.runner = runner
            self.renderer_name = runner.ctx.info["GL_RENDERER"]
            if self.reload_every is not None:
                self.reloader = Reloader(
                    runner,
                    self.loaded,
                    default_roots(self.loaded),
                    sound=self.sound,
                    on_event=self._on_reload,
                )
            self._started = time.perf_counter()
        elapsed = self.elapsed
        if elapsed >= self.seconds:
            self._sample(elapsed)
            self.done = True
            return False
        if elapsed >= self._next_sample:
            self._sample(elapsed)
            self._next_sample += SAMPLE_SECONDS
        if self._next_touch is not None and self._next_touch <= min(elapsed, self.seconds - _SETTLE_SECONDS):
            os.utime(self.loaded.file)  # its time only, never its content
            self.touches += 1
            self._next_touch += self.reload_every
        if self.reloader is not None:
            before = self.reloads_ok + self.reloads_failed
            self.reloader.poll()
            self._reloading = self.reloads_ok + self.reloads_failed > before
        return True

    def after_frame(self, result: StepResult, render_ms: float) -> None:
        self.frames += 1
        self._render_ms.append(render_ms)
        self._interval_p99 = result.stats.interval_p99_ms
        interval = self.runner.intervals.last
        if self._reloading:
            self._held_up = max(self._held_up, interval)
        elif interval > 0:  # 0 is the first frame
            self._intervals.append(interval)
        if self.window is not None and is_covered(self.window):
            self._covered += 1
        if result.error is not None:
            self.fail(format_error(result.error))

    def fail(self, message: str) -> None:
        self.errors += 1
        self.messages[message] = self.messages.get(message, 0) + 1

    def finish(self) -> bool:
        """Stop watching, write ``summary.json`` and say whether every rule passes."""
        if self.reloader is not None:
            self.reloader.close()
        self._csv_file.close()
        if not self.done:
            self.fail(f"The run ended early, after {self.elapsed if self.runner else 0:.0f} of {self.seconds:g} s.")
        touches = None if self.reload_every is None else self.touches
        paced = self.sound and not any(name in self.renderer_name for name in ("llvmpipe", "softpipe", "SwiftShader"))
        counts = self.reloads_ok, self.reloads_failed
        rules = judge(self.samples, self.seconds, self.errors, touches, *counts, paced=paced)
        passed = all(rule.passed for rule in rules.values())
        summary = {
            "pass": passed,
            "rules": {name: asdict(rule) for name, rule in rules.items()},
            "patch": self.loaded.ref,
            "headless": not self.sound,
            "size": f"{self.size[0]}x{self.size[1]}",
            "renderer": self.renderer_name,
            "seconds": self.seconds,
            "reload_every": self.reload_every,
            "frames": self.frames,
            "errors": self.messages,
            "last_sample": asdict(self.samples[-1]) if self.samples else None,
        }
        path = self.output / "summary.json"
        path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        for name, rule in rules.items():
            print(f"{'PASS' if rule.passed else 'FAIL'}  {name}: {rule.detail}")
        if not paced:
            print("NOT MEASURED  pacing: it takes a window and a graphics card")
        for message, count in self.messages.items():
            print(f"error ({count}x): {message}")
        print(f"{self.frames} frames. Results in {self.output}")
        return passed

    def _on_reload(self, event: ReloadEvent) -> None:
        if event.kind == "reload_ok":
            self.reloads_ok += 1
        elif event.kind == "reload_failed":
            self.reloads_failed += 1
            self.fail(format_error(event.error))

    def _sample(self, elapsed: float) -> None:
        playback = self.runner.playback
        if playback is not None and playback.position() is None and not self._silent:
            self._silent = True
            self.fail("The sound stopped.")
        self.size = self.runner.size
        pool = renderer.target_pool().stats
        fps, p99_ms = rate_and_p99(self._intervals)
        sample = Sample(
            seconds=round(elapsed, 2),
            rss_bytes=self._process.memory_info().rss,
            targets_alive=pool.alive,
            target_bytes=pool.bytes,
            gl_objects_created=pool.created,
            frames=self.frames,
            interval_p99_ms=round(self._interval_p99, 2),
            render_p99_ms=round(float(np.percentile(self._render_ms, 99)), 2) if self._render_ms else 0.0,
            errors=self.errors,
            reloads_ok=self.reloads_ok,
            reloads_failed=self.reloads_failed,
            fps=round(fps, 2),
            p99_ms=round(p99_ms, 2),
            longest_ms=round(max(self._intervals, default=0.0) * 1000, 2),
            reload_ms=round(self._held_up * 1000, 2),
            covered=self._covered,
        )
        self._render_ms.clear()
        self._intervals.clear()
        self._held_up, self._covered = 0.0, 0
        self.samples.append(sample)
        self._csv.writerow(asdict(sample))
        self._csv_file.flush()
        print(
            f"{sample.seconds:7.0f} s  {sample.rss_bytes / 1e6:7.1f} MB  {sample.targets_alive} targets  "
            f"{sample.frames} frames  {sample.fps:.1f} fps  p99 {sample.p99_ms:.1f} ms "
            f"(render {sample.render_p99_ms:.1f} ms)  {sample.reloads_ok} reloads  {sample.errors} errors",
            flush=True,
        )


def run_window(soak: Soak, width: int, height: int) -> None:
    """Soak the engine as ``oblique live`` runs it, until the time is up or the window closes."""
    from oblique.core.oblique_engine import ObliqueEngine

    engine = ObliqueEngine(soak.loaded.patch, width, height, title="Oblique soak", target_fps=FPS)

    def before_frame() -> None:
        soak.window = engine.window
        if not soak.before_frame(engine.runner):
            engine.stop()

    engine.run(before_frame, lambda result: soak.after_frame(result, result.stats.frame_ms))


def run_headless(soak: Soak, width: int, height: int) -> None:
    """Soak a live-mode runner off screen, paced as the engine paces a window without vsync."""
    from oblique.core.gl_context import create_headless_context
    from oblique.core.pacing import FrameLimiter

    ctx = create_headless_context()
    renderer.set_ctx(ctx)
    patch = soak.loaded.patch
    source = patch.audio_output
    if source is not None and not source.is_started:
        source.start()
    runner = FrameRunner(patch, LiveClock(FPS), source, ctx=ctx, size=(width, height))
    limiter = FrameLimiter(FPS, vsync=False)
    try:
        while soak.before_frame(runner):
            began = time.perf_counter()
            result = runner.step()
            ctx.finish()  # as a swap would: nothing queues up, and the GPU's time is counted
            render_ms = (time.perf_counter() - began) * 1000.0
            limiter.present(lambda: None)
            runner.presented()
            soak.after_frame(result, render_ms)
    finally:
        runner.release()
        renderer.cleanup_texture_cache()
        renderer.cleanup_shader_cache()
        ctx.release()


def _positive(text: str) -> float:
    value = float(text)
    if not (value > 0 and math.isfinite(value)):
        raise argparse.ArgumentTypeError(f"{text} is not a positive number")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="soak.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--patch", required=True, help="patch module, module:function or .py file")
    parser.add_argument("--minutes", type=_positive, required=True, help="how long to run")
    parser.add_argument("--size", default="1920x1080", help="WIDTHxHEIGHT of the window (default %(default)s)")
    parser.add_argument("--reload-every", type=_positive, metavar="S", help="touch the patch file every S seconds")
    parser.add_argument("--headless", action="store_true", help="draw off screen, without window or sound")
    parser.add_argument("--output", type=Path, help="folder for the results (default .oblique/soak/<date-time>)")
    args = parser.parse_args(argv)
    try:
        import psutil  # noqa: F401
    except ImportError:
        parser.error("psutil is not installed. Run: pip install -e '.[dev]'")
    seconds = args.minutes * 60.0
    if args.reload_every is not None and args.reload_every > seconds - _SETTLE_SECONDS:
        parser.error(f"--reload-every must be at most {seconds - _SETTLE_SECONDS:g} for a run of this length")
    output = args.output or Path(".oblique") / "soak" / time.strftime("%Y%m%d-%H%M%S")

    sys.path.insert(0, os.getcwd())  # for patch modules of the working directory, as 'oblique' does
    configure_logging("WARNING", log_to_file=False)
    store = ParamStore()
    try:
        width, height = parse_size(args.size)
        build_size = (width, height)
        if not args.headless:
            from oblique.core.oblique_engine import startup_render_size

            build_size = startup_render_size(width, height, None, 1, 1.0)
        with use_store(store):
            with store.rebuild():
                loaded = load_patch(args.patch, *build_size)
            loop_files(loaded.inputs)
            soak = Soak(loaded, seconds, args.reload_every, output, sound=not args.headless)
            try:
                (run_headless if args.headless else run_window)(soak, width, height)
            except KeyboardInterrupt:
                pass  # reported as an early end
            except Exception as exc:
                soak.fail(f"{type(exc).__name__}: {exc}")
            finally:
                passed = soak.finish()
                current = soak.reloader.patch if soak.reloader is not None else loaded
                stop_inputs(current.inputs)
    except (CliError, ObliqueError) as exc:
        parser.error(format_error(exc) if isinstance(exc, ObliqueError) else str(exc))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
