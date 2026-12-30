"""The profiler, on a real GL context, and ``oblique profile``."""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from oblique.core import profiler, renderer
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.patch_loader import load_patch
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.core.targets import read_pixels
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, TexturePass
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def umbra(width: int, height: int) -> Iterator[HeadlessRenderer]:
    def factory(w: int, h: int):
        return load_patch("projects.umbra.patch", w, h).patch

    with HeadlessRenderer(factory, width, height, audio="test:groove") as headless:
        yield headless


def test_the_command_names_umbra_s_passes() -> None:
    command = [sys.executable, "-m", "oblique.cli", "profile", "projects.umbra.patch"]
    command += ["--duration", "0.1", "--width", "160", "--height", "90", "--json"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=240)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)["result"]

    assert set(result) == {"passes", "cpu", "frame_ms", "texture_bytes", "renderer"}
    bloom = [("bloom_grade", f"bloom{level}") for level in range(5)]
    expected = {("umbra", "flow"), ("umbra", "main"), ("bloom_grade", "grade"), ("engine", "present"), *bloom}
    assert {(row["module"], row["pass"]) for row in result["passes"]} == expected
    times = [row["gpu_ms"] for row in result["passes"]]
    assert times == sorted(times, reverse=True) and times[0] > 0
    # Apple's timer queries may read 0 for a pass as small as these.
    assert min(times) > 0 or "Apple" in result["renderer"]
    assert all(row["calls"] == 1 for row in result["passes"])
    assert set(result["cpu"]) == set(profiler.CPU_SECTIONS)
    assert result["cpu"]["audio"] > 0 and result["cpu"]["uniforms"] > 0
    assert result["frame_ms"]["p50"] <= result["frame_ms"]["p99"]
    assert result["texture_bytes"] > 0


def test_the_passes_add_up_to_the_frame_s_gpu_time() -> None:
    with umbra(64, 36) as headless:
        software = "llvmpipe" in headless.ctx.info["GL_RENDERER"]
    # On a GPU a small frame costs less than handing it over does, which no pass accounts for.
    with umbra(*((480, 270) if software else (1920, 1080))) as headless:
        run = headless.runner.profiler

        def step(index: int) -> float:
            began = time.perf_counter()
            headless.step(10.0 + index / 60)
            headless.ctx.finish()
            return (time.perf_counter() - began) * 1000.0

        for index in range(5):
            step(index)
        run.enable()
        unprofiled = []
        for index in range(5, 45, 2):
            run.enabled = False  # every other frame runs untimed, and measures the frame as a whole
            unprofiled.append(step(index))
            run.enabled = True
            step(index + 1)
        run.flush()
        measured = run.snapshot()

    in_passes = sum(row["gpu_ms"] for row in measured["passes"])
    on_cpu = sum(measured["cpu"][section] for section in ("tick", "uniforms", "audio"))
    assert in_passes == pytest.approx(statistics.mean(unprofiled) - on_cpu, rel=0.2)


def test_queries_are_issued_only_when_on_and_are_used_again(monkeypatch) -> None:
    with umbra(64, 36) as headless:
        ctx, run = headless.ctx, headless.runner.profiler
        made = []
        query = ctx.query
        monkeypatch.setattr(ctx, "query", lambda **kwargs: made.append(query(**kwargs)) or made[-1])
        times = iter(range(1000))

        def render(frames: int) -> None:
            for _ in range(frames):
                headless.step(next(times) / 60)

        render(3)
        assert made == [] and run.snapshot()["passes"] == []

        run.enable()
        run.queries = True  # a software renderer would not choose them, as its times are wrong
        render(10)
        warm = len(made)
        assert warm > 0
        render(10)
        assert len(made) == warm
        assert sum(row["calls"] for row in run.snapshot()["passes"]) == 9  # flow, 5 blooms, 2 roots, present
        run.disable()
        render(3)
        assert len(made) == warm


class _Counter(BaseAVModule):
    """Two passes that share a name, each adding its own step to its previous value."""

    frag_shader_path = "shaders/passthrough.frag"

    def __init__(self, shader: str) -> None:
        super().__init__(BaseAVParams(width=4, height=4))
        self.passes = [
            TexturePass(shader, {"u_step": step}, ping_pong=True, name="count", inherit_parent_uniforms=False)
            for step in (0.125, 0.25)
        ]

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_texture": self.passes[0], "u_other": self.passes[1]}


def test_passes_that_share_a_name_keep_their_own_history(tmp_path) -> None:
    shader = tmp_path / "count.frag"
    shader.write_text(
        "#version 330 core\nuniform sampler2D u_previous; uniform float u_step; out vec4 c;\n"
        "void main() { c = vec4(texelFetch(u_previous, ivec2(0), 0).r + u_step); }\n"
    )
    ctx = create_gpu_context()
    renderer.set_ctx(ctx)
    module = _Counter(str(shader))
    patch = load_patch("tests/reference_patches/ref_chain.py", 4, 4).patch
    patch.tick_callback = lambda t: module
    runner = FrameRunner(patch, OfflineClock(0.0, 60), mode="offline", ctx=ctx, size=(4, 4))
    runner.profiler.enable()
    for _ in range(3):
        runner.step()
    runner.profiler.flush()

    rows = {row["pass"]: row for row in runner.profiler.snapshot()["passes"] if row["module"] == "_counter"}
    assert set(rows) == {"count", "count_2", "main"}
    values = []
    for name in ("count", "count_2"):
        kept = renderer.target_pool().acquire_persistent(module.uid, f"{name}:0", 4, 4, "rgba16f", 0x2600)
        values.append(read_pixels(kept.texture)[0, 0, 0])
    assert values == [3 * 0.125, 3 * 0.25]
    renderer.cleanup_shader_cache()
    renderer.cleanup_texture_cache()
    ctx.release()
