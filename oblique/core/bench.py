"""Benchmark a patch: frame time, CPU time, GL allocations and texture memory.

Frames are rendered off screen as fast as possible, with ``ctx.finish()`` after each one so
that GPU time is counted. Patch time advances by 1/60 s per frame from 10 s, and the audio is
stepped with it, as in ``oblique render``.

There are no pass or fail thresholds: times on software rendering are too noisy for them.

:func:`profile` renders the same way, with the runner's profiler on, and says which pass costs
the time.
"""

from __future__ import annotations

import importlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from oblique.core.errors import CliError, ExitCode
from oblique.core.frame import frame_count
from oblique.core.headless_renderer import HeadlessRenderer, resolve_audio
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.patch_loader import load_patch
from oblique.core.profiler import percentiles
from oblique.core.renderer import (
    cleanup_last_good_cache,
    cleanup_shader_cache,
    cleanup_texture_cache,
    target_pool,
)
from oblique.testing.golden import load_reference, reference_names

PatchFactory = Callable[[int, int], ObliquePatch]

FPS = 60  # patch time step only; frames are not paced
START_SECONDS = 10.0  # patch and audio time of the first frame: inside the groove of test:groove
PROFILE_WARMUP = 30  # frames rendered before a profile starts
SUITE_PROJECT = "projects.umbra.patch"
SUITE_OUTPUT = "bench.json"
_SECTIONS = ("frame_ms", "fps", "cpu_ms", "gl_objects_per_frame", "texture_bytes")


def parse_size(text: str) -> tuple[int, int]:
    """Turn ``"1920x1080"`` into ``(1920, 1080)``."""
    match = re.fullmatch(r"([1-9]\d*)x([1-9]\d*)", text.lower())
    if match is None:
        raise CliError(f"Invalid size '{text}'.", "Use WIDTHxHEIGHT, for example 1920x1080.", ExitCode.USAGE)
    return int(match[1]), int(match[2])


def run_bench(
    factory: PatchFactory,
    *,
    name: str,
    width: int = 1920,
    height: int = 1080,
    frames: int = 300,
    warmup: int = 30,
    audio: str = "test:groove",
) -> dict[str, Any]:
    """Render ``warmup + frames`` frames of the patch *factory* builds and measure the last *frames*."""
    if frames <= 0 or warmup < 0:
        raise CliError("--frames must be > 0 and --warmup >= 0.", "See 'oblique bench --help'.", ExitCode.USAGE)
    resolve_audio(audio)  # fail before touching the GL caches
    _clear_caches()

    frame_ms = np.zeros(frames)
    tick_ms = np.zeros(frames)
    render_ms = np.zeros(frames)
    created = 0

    with HeadlessRenderer(factory, width, height, audio=audio) as renderer:
        ctx = renderer.ctx
        stats = target_pool().stats  # new with the renderer's context
        for index in range(warmup + frames):
            if index == warmup:
                created = stats.created
            t = START_SECONDS + index / FPS
            start = time.perf_counter()
            step = renderer.step(t).stats
            ctx.finish()
            done = time.perf_counter()
            if index >= warmup:
                i = index - warmup
                tick_ms[i] = step.tick_ms
                render_ms[i] = step.render_ms
                frame_ms[i] = (done - start) * 1000.0
        created = stats.created - created
        texture_bytes = stats.bytes
        renderer_name = ctx.info["GL_RENDERER"]

    p50, p95, p99 = np.percentile(frame_ms, (50, 95, 99))
    return {
        "patch": name,
        "size": f"{width}x{height}",
        "frames": frames,
        "warmup": warmup,
        "audio": audio,
        "frame_ms": {
            "p50": round(float(p50), 3),
            "p95": round(float(p95), 3),
            "p99": round(float(p99), 3),
            "max": round(float(frame_ms.max()), 3),
        },
        "fps": round(frames * 1000.0 / float(frame_ms.sum()), 2),
        "cpu_ms": {"tick": round(float(tick_ms.mean()), 3), "render": round(float(render_ms.mean()), 3)},
        "gl_objects_per_frame": round(created / frames, 3),
        "texture_bytes": texture_bytes,
        "renderer": renderer_name,
    }


@dataclass(frozen=True)
class ProfileResult:
    """What a patch's frames cost, as :meth:`oblique.core.profiler.Profiler.snapshot` describes.

    ``frame_ms`` is here the time until the GPU had finished each frame.
    """

    passes: list[dict[str, Any]]
    cpu: dict[str, float]
    frame_ms: dict[str, float]
    texture_bytes: int
    renderer: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def profile(
    patch: str, duration: float = 5.0, width: int = 1920, height: int = 1080, audio: str = "test:groove"
) -> ProfileResult:
    """Render *duration* seconds of *patch* at 60 frames a second, after a warm-up, and time them.

    *patch* is a patch reference: a module or file path, with an optional ``:function``.
    """
    if not duration > 0:
        raise CliError("--duration must be > 0.", "See 'oblique profile --help'.", ExitCode.USAGE)
    resolve_audio(audio)
    _clear_caches()

    frames = max(1, frame_count(duration, FPS))
    frame_ms: list[float] = []
    factory = lambda w, h: load_patch(patch, w, h).patch  # noqa: E731
    with HeadlessRenderer(factory, width, height, audio=audio) as renderer:
        profiler = renderer.runner.profiler
        for index in range(PROFILE_WARMUP + frames):
            if index == PROFILE_WARMUP:
                profiler.enable(window=frames)
            start = time.perf_counter()
            renderer.step(START_SECONDS + index / FPS)
            renderer.ctx.finish()
            if index >= PROFILE_WARMUP:
                frame_ms.append((time.perf_counter() - start) * 1000.0)
        profiler.flush()
        measured = profiler.snapshot()
    return ProfileResult(**{**measured, "frame_ms": percentiles(frame_ms)})


def format_profile(result: ProfileResult) -> str:
    """Return a profile as readable text."""
    lines = [f"{'module':<24} {'pass':<24} {'size':>11} {'calls':>6} {'gpu ms':>9}"]
    lines.extend(
        f"{row['module']:<24} {row['pass']:<24} {row['width']:>5}x{row['height']:<5} {row['calls']:>6g} "
        f"{row['gpu_ms']:>9.3f}"
        for row in result.passes
    )
    lines.append("cpu ms    " + "  ".join(f"{key} {value}" for key, value in result.cpu.items()))
    lines.append("frame ms  " + "  ".join(f"{key} {value}" for key, value in result.frame_ms.items()))
    lines.append(f"texture bytes  {result.texture_bytes}")
    lines.append(f"renderer  {result.renderer}")
    return "\n".join(lines)


def _clear_caches() -> None:
    """Drop whatever an earlier render in this process left behind."""
    cleanup_shader_cache()
    cleanup_last_good_cache()
    cleanup_texture_cache()


def suite_patches() -> dict[str, PatchFactory]:
    """The reference patches and Umbra, by name."""
    names = reference_names()
    if not names:
        raise CliError("The reference patches were not found.", "Run --suite from a source checkout.", ExitCode.IO)
    patches = {name: load_reference(name) for name in names}
    try:
        patches[SUITE_PROJECT] = importlib.import_module(SUITE_PROJECT).oblique_patch
    except ModuleNotFoundError as exc:
        raise CliError(f"Cannot import {SUITE_PROJECT}.", "Run --suite from a source checkout.", ExitCode.IO) from exc
    return patches


def run_suite(**options: Any) -> dict[str, Any]:
    """Run :func:`run_bench` on every suite patch. Takes the same options."""
    return {"patches": {name: run_bench(factory, name=name, **options) for name, factory in suite_patches().items()}}


def save_result(result: dict[str, Any], path: str) -> None:
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise CliError(f"Cannot write '{path}': {exc}", "Choose a writable path.", ExitCode.IO) from exc


def load_result(path: str) -> dict[str, Any]:
    try:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
        _runs(result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CliError(
            f"Cannot read a benchmark result from '{path}': {exc}",
            "Pass a file written by 'oblique bench --output' or '--suite'.",
            ExitCode.IO,
        ) from exc
    return result


def _runs(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The single runs of a result, by patch name. A patch file goes by its stem, as in the suite."""
    if "patches" in result:
        return dict(result["patches"].items())
    name = result["patch"]
    return {Path(name).stem if name.endswith(".py") else name: result}


def _numbers(run: dict[str, Any]) -> dict[str, float]:
    numbers: dict[str, float] = {}
    for section in _SECTIONS:
        value = run.get(section)
        if isinstance(value, dict):
            numbers.update({f"{section}.{key}": item for key, item in value.items()})
        elif value is not None:
            numbers[section] = value
    return numbers


def format_result(result: dict[str, Any]) -> str:
    """Return a result, single or suite, as readable text."""
    lines: list[str] = []
    for name, run in _runs(result).items():
        lines.append(f"{name}  {run['size']}, {run['frames']} frames after {run['warmup']}, audio {run['audio']}")
        lines.extend(f"  {key:<22} {value}" for key, value in _numbers(run).items())
        lines.append(f"  {'renderer':<22} {run['renderer']}")
    return "\n".join(lines)


def compare(old: dict[str, Any], new: dict[str, Any]) -> str:
    """Return the change of every number from *old* to *new*, patch by patch.

    A single run compared with a suite reports that patch alone.
    """
    before, after = _runs(old), _runs(new)
    lines: list[str] = []
    for name in sorted(before.keys() | after.keys() if "patches" in new else after):
        if name not in before or name not in after:
            lines.append(f"{name}: only in the {'new' if name in after else 'old'} result")
            continue
        a, b = before[name], after[name]
        lines.append(name)
        for key in ("size", "frames", "warmup", "audio", "renderer"):
            if a.get(key) != b.get(key):
                lines.append(f"  note: {key} differs: {a.get(key)} -> {b.get(key)}")
        old_numbers = _numbers(a)
        for key, value in _numbers(b).items():
            if key not in old_numbers:
                continue
            was = old_numbers[key]
            percent = f" ({(value - was) / was:+.1%})" if was else ""
            lines.append(f"  {key:<22} {was} -> {value}  {value - was:+.6g}{percent}")
    return "\n".join(lines)
