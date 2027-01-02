"""FlowFieldModule."""

import numpy as np
import pytest

from oblique.modules.effects.flow_field import FlowFieldModule
from oblique.testing.golden import MAX_MEAN_ABS, MAX_PCT_OVER, diff
from tests.module_bar import assert_module_bar, lines
from tests.modules.motion_helpers import Disc, centroid, render


def test_module_bar(gpu) -> None:
    assert_module_bar(lambda width, height: lines(width, height).to(FlowFieldModule))


def test_no_source_is_black(gpu) -> None:
    from oblique.modules.effects.flow_field import FlowFieldParams

    (frame,) = render(lambda w, h: FlowFieldModule(FlowFieldParams(width=w, height=h)), 160, 90, [0.5])
    assert not frame[..., :3].any()


@pytest.mark.extended
def test_30_and_60_fps_match_after_2_seconds(gpu) -> None:
    def build(width, height):
        return lines(width, height).to(FlowFieldModule)

    (at_30,) = render(build, 480, 270, [2.0], fps=30)
    (at_60,) = render(build, 480, 270, [2.0], fps=60)
    images = [np.round(np.clip(frame[..., :3], 0, 1) * 255).astype(np.uint8) for frame in (at_30, at_60)]
    result = diff(*images)
    assert result.mean_abs <= 3 * MAX_MEAN_ABS and result.pct_over < 3 * MAX_PCT_OVER, result


@pytest.mark.extended
def test_trails_taper_to_true_black(gpu) -> None:
    def build(width, height):
        flash = Disc(width, height, color=lambda t: (4.0, 2.0, 1.0) if t < 0.5 else (0.0, 0.0, 0.0), radius=0.2)
        return flash.to(FlowFieldModule)

    lit, gone = render(build, 160, 90, [0.5, 12.0])
    assert lit[..., :3].max() > 0.5
    assert gone[..., :3].max() == 0.0


@pytest.mark.extended
def test_a_static_source_does_not_blow_out(gpu) -> None:
    def build(width, height):
        return Disc(width, height, radius=0.25).to(FlowFieldModule, sim_scale=0.25)

    early, late = render(build, 160, 90, [8.0, 30.0])
    assert late[..., :3].max() <= 3.1  # the source times the brightest grain
    assert late[..., :3].mean() < 1.5 * early[..., :3].mean()


@pytest.mark.parametrize("velocity, expected", [((0.2, 0.0), (0.2, 0.0)), ((0.0, -0.15), (0.0, -0.15))])
def test_velocity_is_in_frame_heights_per_second(gpu, velocity, expected) -> None:
    def build(width, height):
        dot = Disc(width, height, color=lambda t: (1.0, 1.0, 1.0) if t < 0.04 else (0.0, 0.0, 0.0))
        field = Disc(width, height, color=(*velocity, 0.0), radius=-1.0)
        return dot.to(FlowFieldModule, velocity=field, decay=0.0, inject=60.0)

    start, end = render(build, 320, 180, [1 / 30, 1.0 + 1 / 30])
    moved = np.subtract(centroid(end), centroid(start))
    assert moved == pytest.approx(expected, abs=0.012)


@pytest.mark.extended
def test_dye_fades_at_the_frame_edge(gpu) -> None:
    def build(width, height):
        return Disc(width, height, radius=-1.0).to(FlowFieldModule, flow=4.0)

    (frame,) = render(build, 320, 180, [3.0])
    edge = np.concatenate([frame[0, :, 0], frame[-1, :, 0], frame[:, 0, 0], frame[:, -1, 0]])
    assert edge.mean() < 0.5 * frame[40:-40, 40:-40, 0].mean()


def test_a_warmed_up_frame_makes_no_gl_objects(gpu) -> None:
    from oblique import ObliquePatch
    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.core.renderer import target_pool

    module = lines(160, 90).to(FlowFieldModule)
    with HeadlessRenderer(ObliquePatch(tick_callback=lambda t: module), 160, 90) as renderer:
        for i in range(3):
            renderer.step(i / 30)
        created = target_pool().stats.created
        for i in range(3, 13):
            renderer.step(i / 30)
        assert target_pool().stats.created == created
