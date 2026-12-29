"""EchoModule."""

import numpy as np
import pytest

from oblique import ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.echo import EchoModule
from oblique.testing.golden import MAX_MEAN_ABS, MAX_PCT_OVER, diff
from tests.module_bar import assert_module_bar, lines
from tests.modules.motion_helpers import Disc, centroid, render


def test_module_bar(gpu) -> None:
    assert_module_bar(lambda width, height: lines(width, height).to(EchoModule, interval=0.1))


def _clicks(width: int, height: int) -> ObliquePatch:
    """A frame that lights up while the first click of test:click120 is heard, through 4 taps at 0.25 s."""
    from oblique import AudioFeatures, AudioFileInput

    audio = AudioFileInput(str(ensure_test_audio("click120")))
    features = AudioFeatures(audio)
    flash = Disc(
        width,
        height,
        color=lambda t: (1.0, 1.0, 1.0) if t < 0.4 and features.hat > 0.7 else (0.0, 0.0, 0.0),
        radius=-1.0,
    )
    echo = flash.to(EchoModule, taps=4, interval=0.25, decay=0.5)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: echo)


@pytest.mark.parametrize("fps", [30, 60])
def test_each_flash_comes_back_at_the_interval(gpu, fps: int) -> None:
    times = [i / fps for i in range(int(1.2 * fps))]
    brightness = [frame[..., 0].mean() for frame in render(None, 64, 36, times, fps=fps, patch=_clicks)]

    lit = [(t, value) for t, value in zip(times, brightness, strict=True) if value > 0.01]
    onsets = [(t, value) for i, (t, value) in enumerate(lit) if i == 0 or t - lit[i - 1][0] > 0.1]
    first = onsets[0][0]
    assert [t - first for t, _ in onsets] == pytest.approx([0.0, 0.25, 0.5, 0.75], abs=1 / 30 + 1e-6)
    assert [value for _, value in onsets] == pytest.approx([1.0, 0.5, 0.25, 0.125], abs=0.01)


def test_30_and_60_fps_agree(gpu) -> None:
    def build(width, height):
        return lines(width, height).to(EchoModule, interval=0.3, decay=0.7, zoom=0.9)

    (at_30,) = render(build, 480, 270, [1.5], fps=30)
    (at_60,) = render(build, 480, 270, [1.5], fps=60)
    images = [np.round(np.clip(frame[..., :3], 0, 1) * 255).astype(np.uint8) for frame in (at_30, at_60)]
    result = diff(*images)
    assert result.mean_abs <= 3 * MAX_MEAN_ABS and result.pct_over < 3 * MAX_PCT_OVER, result


def test_long_echoes_still_reach_back_by_time(gpu) -> None:
    """7 taps at 1 s reach 6 s back, past what 64 slots hold at 60 a second."""

    def build(width, height):
        flash = Disc(width, height, color=lambda t: (1.0, 1.0, 1.0) if t < 0.02 else (0.0, 0.0, 0.0), radius=-1.0)
        return flash.to(EchoModule, taps=7, interval=1.0, decay=1.0)

    frames = render(build, 64, 36, [3.0, 6.0, 6.5], fps=30)
    assert [frame[..., 0].mean() for frame in frames] == pytest.approx([1.0, 1.0, 0.0], abs=0.01)


def test_zoom_rotate_and_hue_add_up_per_copy(gpu) -> None:
    def build(width, height):
        red = Disc(
            width,
            height,
            color=lambda t: (1.0, 0.0, 0.0) if t < 0.02 else (0.0, 0.0, 0.0),
            center=(0.15, 0.0),
            radius=0.03,
        )
        return red.to(
            EchoModule, taps=3, interval=0.2, decay=1.0, zoom=1.3, rotate=90.0, hue_shift=1 / 3, sim_scale=1.0
        )

    first, second = render(build, 320, 180, [0.2, 0.4])
    assert centroid(first) == pytest.approx((0.0, 0.15 * 1.3), abs=0.006)
    assert centroid(second) == pytest.approx((-0.15 * 1.3**2, 0.0), abs=0.006)
    channels = [frame[..., :3].sum(axis=(0, 1)) for frame in (first, second)]
    assert channels[0].argmax() == 1 and channels[1].argmax() == 2  # red to green to blue


def test_the_ring_is_made_once_and_counted(gpu) -> None:
    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.core.renderer import target_pool

    module = lines(320, 180).to(EchoModule)
    with HeadlessRenderer(ObliquePatch(tick_callback=lambda t: module), 320, 180) as renderer:
        renderer.step(0.0)
        renderer.step(1 / 30)
        created, held = target_pool().stats.created, target_pool().stats.bytes
        for i in range(2, 80):
            renderer.step(i / 30)
        assert target_pool().stats.created == created
        assert target_pool().stats.bytes == held
        assert held >= 64 * 160 * 90 * 8
