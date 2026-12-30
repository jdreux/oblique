"""The render target pool, on a real GL context."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import moderngl
import numpy as np
import pytest

from oblique import BaseAVModule, BaseAVParams, TexturePass
from oblique.core import bench, frame, renderer
from oblique.core.targets import TargetPool, read_pixels
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.feedback import FeedbackModule
from tests.conftest import create_gpu_context
from tests.utils.suites import core_only

RGBA32F = "rgba32f"


@pytest.fixture
def pool() -> Iterator[TargetPool]:
    ctx = create_gpu_context()  # a new one, so that the stats start at zero
    renderer.set_ctx(ctx)
    yield renderer.target_pool()
    renderer.cleanup_shader_cache()
    renderer.cleanup_texture_cache()
    ctx.release()


@contextmanager
def one_frame() -> Iterator[None]:
    frame.begin_frame(frame.unframed_context())
    try:
        yield
    finally:
        frame.end_frame()


def run_frames(count: int) -> None:
    for _ in range(count):
        with one_frame():
            pass


def feedback(size: int) -> FeedbackModule:
    source = VisualNoiseModule(VisualNoiseParams(width=size, height=size))
    return source.to(FeedbackModule)


def test_a_transient_target_is_reused_only_after_a_frame_ends(pool) -> None:
    outside = pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
    with one_frame():
        inside = pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
        assert inside is not outside

    again = [pool.acquire(4, 4, RGBA32F, moderngl.NEAREST) for _ in range(2)]
    assert set(again) == {inside, outside}
    assert (pool.stats.created, pool.stats.alive, pool.stats.bytes) == (4, 2, 2 * 4 * 4 * 16)
    assert pool.acquire(4, 4, RGBA32F, moderngl.LINEAR) not in again


def test_a_failed_frame_returns_its_leases(pool) -> None:
    with pytest.raises(ValueError), one_frame():
        first = pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
        raise ValueError
    assert pool.acquire(4, 4, RGBA32F, moderngl.NEAREST) is first


def test_a_persistent_target_starts_as_zeros_even_when_reused(pool) -> None:
    used = pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
    used.fbo.clear(1.0, 1.0, 1.0, 1.0)
    run_frames(1)

    kept = pool.acquire_persistent(1, "a", 4, 4, RGBA32F, moderngl.NEAREST)
    assert kept is used
    assert not np.frombuffer(kept.texture.read(), dtype=np.float32).any()
    kept.fbo.clear(1.0, 1.0, 1.0, 1.0)
    run_frames(1)
    assert pool.acquire_persistent(1, "a", 4, 4, RGBA32F, moderngl.NEAREST) is kept
    assert np.frombuffer(kept.texture.read(), dtype=np.float32).all()
    pool.release_owner(1)
    run_frames(1)
    assert pool.stats.alive == 0


def test_idle_targets_are_released_after_the_trim_window(pool) -> None:
    pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
    run_frames(600)
    assert pool.stats.alive == 1
    run_frames(1)
    assert (pool.stats.alive, pool.stats.bytes) == (0, 0)


def test_after_a_size_change_the_alive_count_returns(pool) -> None:
    module = feedback(8)

    def render(size: int) -> None:
        with one_frame():
            module.render_texture(pool.ctx, size, size, 0.0)

    for _ in range(3):
        render(8)
    before = pool.stats.alive
    for _ in range(3):
        render(16)
    assert pool.stats.alive > before
    run_frames(600)
    render(16)
    assert pool.stats.alive == before


def test_deleting_a_module_frees_its_persistent_targets(pool) -> None:
    module = feedback(8)
    for _ in range(3):
        with one_frame():
            module.render_texture(pool.ctx, 8, 8, 0.0)
    alive = pool.stats.alive

    del module
    run_frames(2)
    # Both ping-pong targets are gone; the free list still holds the source's.
    assert pool.stats.alive == alive - 2


def test_passes_bind_the_previous_framebuffer_again(pool) -> None:
    """The window draws the result into whatever was bound before the patch rendered."""
    window = pool.acquire(8, 8, RGBA32F, moderngl.NEAREST).fbo
    window.use()
    feedback(8).render_texture(pool.ctx, 8, 8, 0.0)
    assert pool.ctx.fbo is window


@pytest.mark.parametrize(
    "name", core_only(sorted(bench.suite_patches()), "ref_audio", "ref_chain", "ref_feedback", "projects.umbra.patch")
)
def test_no_gl_objects_are_made_after_warmup(name, monkeypatch) -> None:
    made: list[str] = []
    for method in ("texture", "framebuffer", "buffer", "program", "vertex_array", "simple_vertex_array"):
        real = getattr(moderngl.Context, method)

        def spy(ctx, *args, _real=real, _method=method, **kwargs):
            made.append(_method)
            return _real(ctx, *args, **kwargs)

        monkeypatch.setattr(moderngl.Context, method, spy)

    counted_from_warmup: list[int] = []
    factory = bench.suite_patches()[name]

    def watched(width: int, height: int):
        patch = factory(width, height)
        tick = patch.tick_callback

        def counting_tick(t: float):
            if len(counted_from_warmup) == 30:
                made.clear()
            counted_from_warmup.append(0)
            return tick(t)

        patch.tick_callback = counting_tick
        return patch

    result = bench.run_bench(watched, name=name, width=160, height=90, frames=10, warmup=30)

    assert result["gl_objects_per_frame"] == 0
    assert made == []


@pytest.mark.parametrize(("fmt", "pixel_bytes"), [("rgba8", 4), ("rgba16f", 8), ("rgba32f", 16)])
def test_each_format_holds_its_bytes_and_reads_back_as_float32(pool, fmt, pixel_bytes) -> None:
    target = pool.acquire(4, 2, fmt, moderngl.NEAREST)
    target.fbo.clear(1.0, 0.0, 1.0, 1.0)

    assert pool.stats.bytes == 4 * 2 * pixel_bytes
    pixels = read_pixels(target.texture)
    assert pixels.dtype == np.float32 and pixels.shape == (2, 4, 4)
    assert (pixels == [1.0, 0.0, 1.0, 1.0]).all()


def test_an_unknown_format_is_named_in_the_error(pool) -> None:
    with pytest.raises(ValueError, match="'rgb10'.*rgba8, rgba16f, rgba32f"):
        pool.acquire(4, 4, "rgb10", moderngl.NEAREST)


class Layered(BaseAVModule):
    """A ping-pong root in the class's format over one pass in the class's format and one in its own."""

    frag_shader_path = "shaders/passthrough.frag"
    texture_format = "rgba8"

    def __init__(self) -> None:
        super().__init__(BaseAVParams(4, 4))
        self.texture_pass.ping_pong = True

    def prepare_uniforms(self, t: float) -> dict:
        return {
            "u_texture": TexturePass("shaders/passthrough.frag"),
            "u_other": TexturePass("shaders/passthrough.frag", format="rgba32f"),
        }


def test_a_pass_format_overrides_the_module_format_and_history_shares_it(pool, monkeypatch) -> None:
    previous: list[str] = []
    real = pool.acquire_persistent

    def spy(*args):
        previous.append(args[4])
        return real(*args)

    monkeypatch.setattr(pool, "acquire_persistent", spy)
    with one_frame():
        assert Layered().render_texture(pool.ctx, 4, 4, 0.0).dtype == "f1"
        assert [target.fmt for target in pool._leased] == ["rgba8", "rgba32f"]
    # The history that is read, then the target that is drawn.
    assert previous == ["rgba8", "rgba8"]


def test_modules_draw_in_half_floats_unless_they_say_otherwise(pool) -> None:
    with one_frame():
        assert feedback(8).render_texture(pool.ctx, 8, 8, 0.0).dtype == "f2"


def test_moved_targets_keep_their_picture_and_the_unused_ones_go(pool) -> None:
    old, other, new, hidden = -1, -2, -3, -4  # not the uid of any module, which may die at any time
    kept = pool.acquire_persistent(old, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST)
    kept.fbo.clear(1.0, 1.0, 1.0, 1.0)
    pool.acquire_persistent(old, "gone:0", 4, 4, RGBA32F, moderngl.NEAREST)
    unseen = pool.acquire_persistent(other, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST)
    pool.move_owner(old, new)
    pool.move_owner(other, hidden)
    run_frames(2)
    assert pool.stats.alive == 3  # until the new owner draws, it is not known which it uses

    with one_frame():
        assert pool.acquire_persistent(new, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST) is kept
    assert pool.stats.alive == 2
    assert read_pixels(kept.texture).min() == 1.0
    assert pool.acquire_persistent(hidden, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST) is unseen
    pool.release_all_but({hidden})
    assert pool.stats.alive == 1


def test_nothing_made_in_scratch_stays_and_nothing_else_is_touched(pool) -> None:
    kept = pool.acquire_persistent(-1, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST)
    kept.fbo.clear(1.0, 1.0, 1.0, 1.0)
    pool.upload(-1, 2, 2, bytes(16))
    pool.release_owner(-9)
    pool.acquire_persistent(-9, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST)
    alive, held = pool.stats.alive, pool.stats.bytes
    with pytest.raises(ValueError), pool.scratch():
        with one_frame():
            assert pool.acquire_persistent(-1, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST) is not kept
            pool.acquire(4, 4, RGBA32F, moderngl.NEAREST)
            pool.upload(-1, 2, 2, bytes(16))
        raise ValueError
    assert (pool.stats.alive, pool.stats.bytes) == (alive, held)
    assert pool.acquire_persistent(-1, "trail:0", 4, 4, RGBA32F, moderngl.NEAREST) is kept
    run_frames(1)
    assert pool.stats.alive == alive - 1  # an owner that died before or during the block is still let go


def test_an_uploaded_image_goes_with_its_owner(pool) -> None:
    pool.upload(-1, 2, 2, bytes(16))
    pool.upload(-2, 2, 2, bytes(16))
    pool.release_owner(-1)
    run_frames(1)
    assert pool.stats.bytes == 16
