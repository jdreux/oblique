"""Offline renders move the audio with the picture."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from oblique.core.errors import CliError, ExitCode
from oblique.core.frame import current_frame, frame_count
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio import sources
from oblique.inputs.audio.core import AudioDeviceInput, AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams
from oblique.processing.normalized_amplitude import NormalizedAmplitudeOperator
from oblique.testing.golden import PATCH_DIR, load_reference, reference_names

REPO = Path(__file__).resolve().parents[1]

_SHADER = """#version 330 core
uniform float u_level;
out vec4 fragColor;
void main() { fragColor = vec4(vec3(u_level), 1.0); }
"""


class _Level(BaseAVModule):
    def __init__(self, shader: str, operator) -> None:
        super().__init__(BaseAVParams(width=8, height=8))
        self.texture_pass.frag_shader_path = shader
        self.operator = operator

    frag_shader_path = ""

    def prepare_uniforms(self, t: float):
        return {"u_level": self.operator.process()}


def level_factory(tmp_path: Path, listen_to: str | None = None):
    """A patch whose brightness is the amplitude over the last frame at 30 fps.

    With *listen_to*, the operator hears that test signal instead of the patch's ``audio_output``.
    """
    shader = tmp_path / "level.frag"
    shader.write_text(_SHADER)

    def factory(width: int, height: int) -> ObliquePatch:
        output = AudioFileInput(str(ensure_test_audio("silence" if listen_to else "click120")))
        heard = AudioFileInput(str(ensure_test_audio(listen_to))) if listen_to else output
        operator = NormalizedAmplitudeOperator(heard)
        # The default 1024 samples are shorter than a frame, so a click could fall between two frames.
        operator.window = heard.sample_rate // 30
        module = _Level(str(shader), operator)
        return ObliquePatch(audio_output=output, tick_callback=lambda t: module)

    return factory


def levels(frames) -> list[float]:
    return [float(frame[0, 0, 0]) for frame in frames]


@pytest.mark.parametrize("listen_to", [None, "click120"], ids=["audio_output", "another_input"])
def test_brightest_frames_are_the_first_after_each_click(gpu, tmp_path, listen_to):
    with HeadlessRenderer(level_factory(tmp_path, listen_to), 8, 8) as renderer:
        seen = levels(renderer.iter_frames([i / 30 for i in range(60)], fps=30))

    # Clicks end 1 ms after 0, 0.5, 1 and 1.5 s.
    assert [i for i, level in enumerate(seen) if level == max(seen)] == [1, 16, 31, 46]
    assert max(seen) == pytest.approx(0.746, abs=0.001)
    assert sorted(set(seen)) == [0.0, max(seen)]


def test_single_frames_do_not_influence_each_other(gpu):
    with HeadlessRenderer(load_reference("ref_feedback"), 32, 18) as renderer:
        first = renderer.render_single(1.0)
        renderer.render_single(2.0)
        assert np.array_equal(renderer.render_single(1.0), first)


@pytest.mark.parametrize(("t", "warmup", "times"), [(0.0, 2.0, 1), (0.5, 2.0, 16), (5.0, 2.0, 61), (5.0, 0.0, 1)])
def test_a_single_frame_is_the_end_of_a_run(gpu, t, warmup, times):
    seen: list[tuple[int, float, float]] = []
    module = load_reference("ref_generative")(8, 8).tick(0.0)

    def tick(at: float):
        frame = current_frame()
        seen.append((frame.index, frame.t, frame.dt))
        return module

    with HeadlessRenderer(ObliquePatch(tick_callback=tick), 8, 8, warmup=warmup) as renderer:
        renderer.render_single(t)

    assert [index for index, _, _ in seen] == list(range(times))
    assert seen[-1][1] == t
    assert seen[0][1] == pytest.approx(t - (times - 1) / 30)
    assert {dt for _, _, dt in seen} == {1 / 30}


def test_one_frame_equals_the_last_of_a_sequence(gpu):
    with HeadlessRenderer(load_reference("ref_audio"), 64, 36, audio="test:groove") as renderer:
        single = renderer.render_single(30.0)
        *_, last = renderer.iter_frames([28.0 + i / 30 for i in range(61)], fps=30)

    assert np.array_equal(single, last)


def _render(*args: str) -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "oblique.cli", "render", str(PATCH_DIR / "ref_audio.py"), *args]
    return subprocess.run(command, capture_output=True, text=True, cwd=REPO, timeout=120)


def test_cli_one_frame_equals_the_last_of_a_sequence(gpu, tmp_path):
    size = ("--width", "64", "--height", "36", "--audio", "test:groove")
    single = _render("--t", "30", "--output", str(tmp_path / "one.png"), *size)
    sequence = _render("--start", "28", "--duration", "2.033", "--fps", "30", "--output-dir", str(tmp_path), *size)

    assert single.returncode == 0 and sequence.returncode == 0, single.stderr + sequence.stderr
    assert len(list(tmp_path.glob("frame_*.png"))) == 61
    assert (tmp_path / "one.png").read_bytes() == (tmp_path / "frame_0060.png").read_bytes()


@pytest.mark.parametrize("name", reference_names())
def test_a_sequence_is_byte_identical_twice(gpu, tmp_path, name):
    with HeadlessRenderer(load_reference(name), 32, 18) as renderer:
        runs = [renderer.render_sequence([1 + i / 30 for i in range(5)], str(tmp_path / run)) for run in "ab"]

    first, second = ([Path(path).read_bytes() for path in run] for run in runs)
    assert first == second


def test_inspect_reports_the_audio_before_t(gpu):
    with HeadlessRenderer(load_reference("ref_audio"), 16, 9, audio="test:click120", warmup=0) as renderer:
        hit, miss = renderer.inspect(0.52), renderer.inspect(0.4)

    assert hit["audio_peak"] == pytest.approx(1.0, abs=1e-4)
    assert hit["audio_rms"] == pytest.approx((44 / 2205) ** 0.5, abs=1e-3)
    assert (miss["audio_rms"], miss["audio_peak"]) == (0.0, 0.0)


def test_frame_count_rounds():
    assert [frame_count(0.1 * 30, 10), frame_count(0.7, 10), frame_count(61 / 30, 30), frame_count(0, 30)] == [
        30,
        7,
        61,
        1,
    ]


@pytest.mark.parametrize(
    ("audio", "code"),
    [
        ("device:x", ExitCode.USAGE),
        ("test:nope", ExitCode.USAGE),
        ("nonsense", ExitCode.USAGE),
        ("no.wav", ExitCode.IO),
    ],
)
def test_cli_refuses_a_bad_audio_source(audio, code):
    completed = _render("--inspect", "--audio", audio)

    assert completed.returncode == code
    assert completed.stderr.startswith("error: ") and "Traceback" not in completed.stderr


def test_audio_needs_a_factory():
    with pytest.raises(ValueError, match="factory"):
        HeadlessRenderer(load_reference("ref_audio")(8, 8), 8, 8, audio="test:groove")


def test_a_missing_sound_card_hints_at_a_test_signal(monkeypatch):
    def no_card(self):
        raise ValueError("No input device matching")

    monkeypatch.setitem(sys.modules, "sounddevice", type(sys)("sounddevice"))
    monkeypatch.setattr(sources.DeviceSource, "device_info", no_card)

    with pytest.raises(CliError) as caught:
        HeadlessRenderer(lambda w, h: ObliquePatch(lambda t: None, AudioDeviceInput()), 8, 8)

    assert caught.value.exit_code == ExitCode.DEVICE
    assert "--audio test:groove" in caught.value.hint
