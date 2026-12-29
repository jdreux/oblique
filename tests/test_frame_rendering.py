"""Modules rendered inside a frame, on a real GL context."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import moderngl
import numpy as np
import pytest

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core import frame, renderer
from oblique.core.errors import ObliqueError
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.runner import FrameRunner, OfflineClock
from oblique.inputs.audio.core import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core import base_av_module
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.testing.golden import load_reference

SIZE = 8

ADD_ONE = """#version 330 core
uniform sampler2D u_previous_frame;
in vec2 v_uv;
out vec4 color;
void main() { color = texture(u_previous_frame, v_uv) + vec4(1.0); }
"""


class CountingModule(BaseAVModule[BaseAVParams, dict]):
    """Every pixel holds the number of times the ping-pong history advanced."""

    frag_shader_path = ""  # set per instance
    ping_pong = True

    def __init__(self, shader: Path) -> None:
        self.frag_shader_path = str(shader)
        super().__init__(BaseAVParams(SIZE, SIZE))
        self.broken = False

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_missing": self._fail} if self.broken else {}

    @property
    def _fail(self) -> None:
        raise ValueError("broken module")


@contextmanager
def open_frame(t: float) -> Iterator[None]:
    """Hold a frame open, to render modules in it by hand."""
    frame.begin_frame(replace(frame.unframed_context(), t=t))
    try:
        yield
    finally:
        frame.end_frame()


@dataclass
class Rig:
    renderer: HeadlessRenderer
    module: CountingModule

    def value(self, size: int = SIZE, filter: int = moderngl.NEAREST) -> float:
        texture = self.module.render_texture(self.renderer.ctx, size, size, 0.0, filter)
        pixels = np.frombuffer(texture.read(), dtype=np.float32)
        # Alpha starts at 0 as well, so all channels count alike.
        assert pixels.min() == pixels.max()
        return float(pixels[0])


@pytest.fixture
def rig(gpu, tmp_path) -> Iterator[Rig]:
    shader = tmp_path / "add_one.frag"
    shader.write_text(ADD_ONE)
    module = CountingModule(shader)
    with HeadlessRenderer(ObliquePatch(tick_callback=lambda t: module), SIZE, SIZE) as r:
        yield Rig(r, module)


@pytest.fixture
def renders(monkeypatch) -> Counter:
    """Counts render_to_texture calls by module class name."""
    counts: Counter = Counter()
    real = base_av_module.render_to_texture

    def counting(module, *args, **kwargs):
        counts[type(module).__name__] += 1
        return real(module, *args, **kwargs)

    monkeypatch.setattr(base_av_module, "render_to_texture", counting)
    return counts


def test_shared_source_renders_once_per_frame(gpu, renders) -> None:
    with HeadlessRenderer(load_reference("ref_shared")(64, 36), 64, 36) as r:
        for index in range(1, 4):
            r.render_frame(index / 30)
            assert renders["CalabiYau"] == index
    assert set(renders.values()) == {3}  # the two branches and the mix as well


def test_history_advances_once_per_frame(rig) -> None:
    for expected in (1.0, 2.0, 3.0):
        with open_frame(0.0):
            assert [rig.value(), rig.value()] == [expected] * 2


def test_outside_a_frame_every_request_renders(rig) -> None:
    assert [rig.value(), rig.value()] == [1.0, 2.0]
    with open_frame(0.0):
        assert [rig.value(), rig.value()] == [3.0, 3.0]
    assert rig.value() == 4.0


def test_each_size_keeps_its_own_trail(rig, renders) -> None:
    for expected in (1.0, 2.0, 3.0, 4.0):
        with open_frame(0.0):
            assert [rig.value(8), rig.value(4), rig.value(8), rig.value(4)] == [expected] * 4
    assert renders["CountingModule"] == 8

    # A size that is no longer rendered is dropped, and starts again from zero.
    for _ in range(3):
        with open_frame(0.0):
            rig.value(8)
    with open_frame(0.0):
        assert [rig.value(8), rig.value(4)] == [8.0, 1.0]


def test_each_filter_renders_but_history_advances_once(rig, renders) -> None:
    for expected in (1.0, 2.0, 3.0):
        with open_frame(0.0):
            assert [rig.value(), rig.value(filter=moderngl.LINEAR)] == [expected] * 2
    assert renders["CountingModule"] == 6


def test_failed_render_leaves_no_memo_and_does_not_advance_history(rig) -> None:
    assert rig.renderer.render_frame(0.0).max() == 1.0

    rig.module.broken = True
    with pytest.raises(ObliqueError, match="broken module"):
        rig.renderer.render_frame(0.1)
    assert frame.frame_serial() is None

    with open_frame(0.2):
        with pytest.raises(ValueError):
            rig.value()
        rig.module.broken = False
        assert rig.value() == 2.0  # the same frame can retry
    assert rig.renderer.render_frame(0.3).max() == 3.0


def test_a_second_runner_does_not_reuse_frames_of_the_first(rig) -> None:
    rig.renderer.render_frame(0.0)
    first = rig.renderer.runner  # the second has the same GL context, and frame index 0 again
    again = FrameRunner(first.patch, OfflineClock(0.0, 60), mode="offline", ctx=first.ctx, size=first.size)
    assert np.frombuffer(again.step().texture.read(), dtype=np.float32).max() == 2.0
    again.release()


def test_textures_survive_the_open_frame(rig) -> None:
    ctx = rig.renderer.ctx
    with open_frame(0.0):
        textures = [rig.module.render_texture(ctx, size, size, 0.0) for size in range(1, 6)]
        textures += [rig.module.render_texture(ctx, 5, 5, 0.0, moderngl.LINEAR)]
        assert len(set(map(id, textures))) == 6  # none is handed out twice
        assert [len(texture.read()) for texture in textures] == [16 * size * size for size in (1, 2, 3, 4, 5, 5)]


def test_history_outlives_any_number_of_other_targets(rig) -> None:
    """The old cache of 64 textures evicted, and released, the history that the next frame read."""
    other = CountingModule(Path(rig.module.frag_shader_path))
    for expected in (1.0, 2.0, 3.0):
        with open_frame(0.0):
            assert rig.value() == expected
            for size in range(1, 71):
                other.render_texture(rig.renderer.ctx, size, 1, 0.0)
        assert renderer.target_pool().stats.alive > 64


def test_two_instances_keep_separate_histories(rig) -> None:
    other = CountingModule(Path(rig.module.frag_shader_path))
    assert other.uid != rig.module.uid
    for expected in (1.0, 2.0, 3.0):
        with open_frame(0.0):
            assert rig.value() == expected
            if expected > 1.0:
                texture = other.render_texture(rig.renderer.ctx, SIZE, SIZE, 0.0)
                assert np.frombuffer(texture.read(), dtype=np.float32).max() == expected - 1.0


def test_history_is_kept_while_a_module_is_not_rendered(rig) -> None:
    assert rig.renderer.render_frame(0.0).max() == 1.0
    for _ in range(3):
        with open_frame(0.0):
            pass
    assert rig.renderer.render_frame(0.1).max() == 2.0


def test_render_frame_describes_the_frame(rig) -> None:
    seen = []
    module = rig.module
    rig.renderer.patch = ObliquePatch(tick_callback=lambda t: seen.append(frame.current_frame()) or module)
    for t in (1.0, 1.5):
        rig.renderer.render_frame(t)
    assert [(f.index, f.t, f.dt, f.audio_time, f.mode) for f in seen] == [
        (0, 1.0, 1 / 60, 1.0, "offline"),
        (1, 1.5, 0.5, 1.5, "offline"),
    ]


def test_every_frame_hears_the_audio_at_its_own_time(gpu) -> None:
    seen: list[tuple[float, float]] = []

    def tick(t: float):
        seen.append((frame.current_frame().audio_time, audio.timeline.head_time))
        return solid

    solid = VisualNoiseModule(VisualNoiseParams(width=16, height=16))
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    with HeadlessRenderer(ObliquePatch(audio_output=audio, tick_callback=tick), 16, 16) as renderer:
        renderer.render_frame(0.5)
        renderer.render_frame(1.0)
        renderer.render_frame(0.25)  # and back again

    assert seen == [(0.5, 0.5), (1.0, 1.0), (0.25, 0.25)]
