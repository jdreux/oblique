"""The same patch, audio and settings always give the same frames.

Every reference patch and ``projects.umbra.patch`` is rendered twice, from two separately built
patches, and must match byte for byte. Those without feedback must also look the same at 30 and
60 fps at equal times. Feedback patches add one step of history per frame, so they differ across
frame rates by design.
"""

from __future__ import annotations

import importlib
import math
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from oblique.testing.golden import reference_names
from tests.utils.suites import core_only

REPO = Path(__file__).resolve().parents[1]
UMBRA = "projects.umbra.patch"
PATCHES = [*reference_names(), UMBRA]
# Patches with a ping-pong pass, which carries a picture from one frame into the next.
FEEDBACK = {
    "ref_feedback": "FeedbackModule blends each frame into the next: a moving picture leaves one copy per frame",
    UMBRA: "UmbraModule advects its dye texture once per frame",
}
FRAMES = 60
FPS = 30
WIDTH, HEIGHT = 320, 180


@pytest.fixture(autouse=True)
def bundled_track(monkeypatch: pytest.MonkeyPatch) -> None:
    """Umbra must play the test track, whatever this shell has set."""
    monkeypatch.delenv("UMBRA_TRACK", raising=False)
    monkeypatch.delenv("UMBRA_DEVICE", raising=False)


def factory_of(name: str) -> Callable:
    # Imported late, so that no stubbed test can leave a fake behind in them.
    if name == UMBRA:
        return importlib.import_module(UMBRA).oblique_patch
    return importlib.import_module("oblique.testing.golden").load_reference(name)


def render(factory: Callable, times: list[float], fps: float, width: int = WIDTH, height: int = HEIGHT) -> list:
    """The frames at *times*, from a newly built patch in a new GL context."""
    headless = importlib.import_module("oblique.core.headless_renderer")
    with headless.HeadlessRenderer(factory, width, height) as renderer:
        return list(renderer.iter_frames(times, fps))


def assert_identical(first: list, second: list) -> None:
    differing = [i for i, (a, b) in enumerate(zip(first, second, strict=True)) if a.tobytes() != b.tobytes()]
    assert not differing, f"frames {differing[:10]} differ between two renders"
    assert any(frame[..., :3].any() for frame in first), "every frame is black, so the check proves nothing"


@pytest.mark.parametrize("name", core_only(PATCHES, "ref_audio", "ref_click", "ref_feedback", UMBRA))
def test_two_renders_are_byte_identical(gpu, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    module = importlib.import_module("oblique.modules.core.base_av_module")
    ping_pong: list[str] = []
    keep = module.BaseAVModule._evict_ping_pong_history

    def spy(self, *args) -> None:  # called after every ping-pong pass
        ping_pong.append(type(self).__name__)
        keep(self, *args)

    monkeypatch.setattr(module.BaseAVModule, "_evict_ping_pong_history", spy)
    factory = factory_of(name)
    times = [i / FPS for i in range(FRAMES)]

    assert_identical(render(factory, times, FPS), render(factory, times, FPS))
    assert bool(ping_pong) == (name in FEEDBACK), f"keep FEEDBACK in step with the patches: {set(ping_pong)}"


@pytest.mark.parametrize("name", core_only([p for p in PATCHES if p not in FEEDBACK], "ref_audio", "ref_click"))
def test_30_and_60_fps_match_at_equal_times(gpu, name: str) -> None:
    golden = importlib.import_module("oblique.testing.golden")
    factory = factory_of(name)
    slow = render(factory, [i / 30 for i in range(FRAMES)], 30)
    fast = render(factory, [i / 60 for i in range(2 * FRAMES - 1)], 60)[::2]
    # ref_click flashes on one frame, the first after a click, so which times are lit depends on
    # the frame rate (test_click.py checks them). Every other time must match like any patch.
    flashes = {math.ceil((k * 0.5 + 44 / 44_100) * 30) for k in range(4)} if name == "ref_click" else set()

    problems = []
    for i, (a, b) in enumerate(zip(slow, fast, strict=True)):
        a, b = (np.round(np.clip(frame[..., :3], 0, 1) * 255).astype(np.uint8) for frame in (a, b))
        result = golden.diff(a, b)
        if i not in flashes and not result.matches:
            problems.append(f"t={i / 30:.3f}: mean_abs={result.mean_abs:.2f}, pct_over={result.pct_over:.2f}%")

    assert not problems, f"{len(problems)} frames differ, first: {problems[:5]}"


_HASH_FRAMES = """
import hashlib, importlib, sys
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.testing.golden import load_reference

name = sys.argv[1]
factory = importlib.import_module(name).oblique_patch if "." in name else load_reference(name)
digest = hashlib.sha256()
with HeadlessRenderer(factory, 160, 90) as renderer:
    for frame in renderer.iter_frames([4.0 + i / 30 for i in range(20)], 30):
        digest.update(frame.tobytes())
print(digest.hexdigest())
"""


@pytest.mark.parametrize("name", [UMBRA, "ref_audio"])
def test_two_processes_give_the_same_frames(gpu, name: str) -> None:
    """Hash seeds and object ids only differ between processes."""
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", _HASH_FRAMES, name],
            cwd=REPO,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(REPO)},
            stdout=subprocess.PIPE,
            text=True,
        )
        for seed in ("1", "2")
    ]
    outputs = [run.communicate(timeout=300)[0] for run in runs]

    assert [run.returncode for run in runs] == [0, 0]
    digests = [output.split()[-1] for output in outputs]  # log lines come before it
    assert len(digests[0]) == 64 and digests[0] == digests[1]


# -- modules that no reference patch shows -------------------------------------

_SHADERTOY = """#version 330 core
uniform vec3 iResolution;
uniform float iTime;
out vec4 fragColor;
void main() {
    fragColor = vec4(gl_FragCoord.xy / iResolution.xy, fract(iTime), 1.0);
}
"""


def _module_factory(name: str, tmp_path: Path) -> Callable:
    def build(width: int, height: int):
        oblique = importlib.import_module("oblique")
        testsignals = importlib.import_module("oblique.inputs.audio.testsignals")
        audio = oblique.AudioFileInput(str(testsignals.ensure_test_audio("groove")))
        size = {"width": width, "height": height}
        if name == "broken_circles":
            module = importlib.import_module("oblique.modules.audio_reactive.broken_circles")
            amplitude = importlib.import_module("oblique.processing.normalized_amplitude")
            levels = [amplitude.NormalizedAmplitudeOperator(audio) for _ in range(5)]
            shown = module.BrokenCirclesModule(module.BrokenCirclesParams(**size, modulators=levels))
        elif name == "mesh_shroud":
            module = importlib.import_module("oblique.modules.audio_reactive.mesh_shroud")
            bands = importlib.import_module("oblique.processing.fft_bands").FFTBands(audio, num_bands=64)
            shown = module.MeshShroudModule(module.MeshShroudParams(**size, amplitude=1.0, fft_bands=bands))
        elif name == "shadertoy":
            module = importlib.import_module("oblique.modules.utility.shadertoy_importer")
            shader = tmp_path / "toy.frag"
            shader.write_text(_SHADERTOY)
            shown = module.ShadertoyModule(module.ShadertoyParams(**size, frag_shader_path=str(shader)))
        else:
            module = importlib.import_module("oblique.modules.audio_reactive.mit_particles")
            shown = module.MITParticlesModule(module.MITParticlesParams(**size, circle_radius=50.0))
        return oblique.ObliquePatch(audio_output=audio, tick_callback=lambda t: shown)

    return build


@pytest.mark.parametrize("name", ["broken_circles", "mesh_shroud", "shadertoy", "mit_particles"])
def test_module_renders_are_byte_identical(gpu, tmp_path: Path, name: str) -> None:
    factory = _module_factory(name, tmp_path)
    times = [i / FPS for i in range(8)]

    assert_identical(render(factory, times, FPS, 160, 90), render(factory, times, FPS, 160, 90))


@pytest.mark.parametrize("fps", [30, 60])
def test_particles_step_by_the_time_between_frames(gpu, tmp_path: Path, fps: int) -> None:
    headless = importlib.import_module("oblique.core.headless_renderer")
    with headless.HeadlessRenderer(_module_factory("mit_particles", tmp_path), 64, 36) as renderer:
        for _ in renderer.iter_frames([0.0, 1 / fps], fps):
            pass
        state = renderer.patch.tick(1 / fps).particle_state_texture

    assert state.uniforms["u_dt"] == pytest.approx(1 / fps)
