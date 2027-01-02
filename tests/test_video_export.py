"""Video export: sound, odd sizes, ffmpeg checks, and the partial-file rule.

Each test renders a few frames at 64x36 so that it runs in seconds. The tests that need ffmpeg
and ffprobe skip only when they are missing from the container; ``OBLIQUE_REQUIRE_GPU=1`` turns a
missing GPU into a failure, as elsewhere.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import oblique.core.headless_renderer as headless
from oblique.core.errors import CliError, ExitCode
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams

pytestmark = pytest.mark.usefixtures("gpu")

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are needed to encode and probe video",
)


def _patch(width: int, height: int, *, sound: bool = True, fail_after: float | None = None) -> ObliquePatch:
    """A noise patch, with the click track as its audio output when *sound* is set."""
    module = VisualNoiseModule(VisualNoiseParams(width=width, height=height))

    def tick(t: float) -> VisualNoiseModule:
        if fail_after is not None and t > fail_after:
            raise RuntimeError("patch failed on purpose")
        return module

    audio = AudioFileInput(str(ensure_test_audio("click120"))) if sound else None
    return ObliquePatch(tick_callback=tick, audio_output=audio)


def _factory(*, sound: bool = True, fail_after: float | None = None):
    def build(width: int, height: int) -> ObliquePatch:
        return _patch(width, height, sound=sound, fail_after=fail_after)

    return build


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(out.stdout)


def _streams(info: dict, kind: str) -> list[dict]:
    return [s for s in info["streams"] if s["codec_type"] == kind]


@needs_ffmpeg
def test_three_second_export_has_one_video_and_one_audio_stream(tmp_path: Path) -> None:
    out = tmp_path / "clip.mp4"
    with HeadlessRenderer(_factory(), 64, 36, audio="test:click120") as renderer:
        renderer.render_video(0.0, 3.0, 30, str(out))

    info = _probe(out)
    assert len(_streams(info, "video")) == 1
    assert len(_streams(info, "audio")) == 1
    video = _streams(info, "video")[0]
    audio = _streams(info, "audio")[0]
    assert (video["width"], video["height"]) == (64, 36)
    assert video["pix_fmt"] == "yuv420p"
    assert video["codec_name"] == "h264"
    assert audio["codec_name"] == "aac"
    assert abs(float(video["duration"]) - 3.0) < 0.05
    assert abs(float(audio["duration"]) - 3.0) < 0.05
    assert abs(float(info["format"]["duration"]) - 3.0) < 0.05
    assert int(video["nb_read_frames"]) == 90
    assert not (tmp_path / "clip.mp4.partial").exists()


@needs_ffmpeg
def test_no_sound_flag_writes_video_only(tmp_path: Path) -> None:
    out = tmp_path / "silent.mp4"
    with HeadlessRenderer(_factory(), 64, 36, audio="test:click120") as renderer:
        renderer.render_video(0.0, 0.5, 30, str(out), sound=False)
    assert _streams(_probe(out), "audio") == []
    assert len(_streams(_probe(out), "video")) == 1


@needs_ffmpeg
def test_patch_without_audio_output_writes_video_only(tmp_path: Path) -> None:
    out = tmp_path / "mute.mp4"
    with HeadlessRenderer(_factory(sound=False), 64, 36) as renderer:
        renderer.render_video(0.0, 0.5, 30, str(out))
    assert _streams(_probe(out), "audio") == []


@needs_ffmpeg
def test_sound_is_padded_past_the_end_of_the_audio(tmp_path: Path) -> None:
    # test:click120 is 10 s long; exporting from 9.5 s for 2 s runs 1.5 s past its end.
    out = tmp_path / "tail.mp4"
    with HeadlessRenderer(_factory(), 64, 36, audio="test:click120") as renderer:
        renderer.render_video(9.5, 11.5, 30, str(out))
    info = _probe(out)
    assert abs(float(_streams(info, "video")[0]["duration"]) - 2.0) < 0.05
    assert abs(float(_streams(info, "audio")[0]["duration"]) - 2.0) < 0.05


@needs_ffmpeg
def test_odd_size_rounds_down_to_even_with_a_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(headless, "warning", warnings.append)
    out = tmp_path / "odd.mp4"
    with HeadlessRenderer(_factory(sound=False), 641, 361) as renderer:
        renderer.render_video(0.0, 0.2, 10, str(out))
        assert (renderer.width, renderer.height) == (641, 361)  # restored after the export
    video = _streams(_probe(out), "video")[0]
    assert (video["width"], video["height"]) == (640, 360)
    assert len(warnings) == 1 and "640x360" in warnings[0]


@needs_ffmpeg
def test_odd_size_with_a_patch_instance_is_cropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(headless, "warning", lambda _msg: None)
    out = tmp_path / "crop.mp4"
    with HeadlessRenderer(_patch(33, 17, sound=False), 33, 17) as renderer:
        renderer.render_video(0.0, 0.2, 10, str(out))
    video = _streams(_probe(out), "video")[0]
    assert (video["width"], video["height"]) == (32, 16)


def test_size_below_two_is_a_usage_error(tmp_path: Path) -> None:
    out = tmp_path / "tiny.gif"
    with HeadlessRenderer(_factory(sound=False), 1, 36) as renderer, pytest.raises(CliError) as err:
        renderer.render_video(0.0, 0.2, 10, str(out))
    assert err.value.exit_code == ExitCode.USAGE
    assert not out.exists()


def test_run_up_renders_but_does_not_write_frames_before_start(tmp_path: Path) -> None:
    out = tmp_path / "runup.gif"
    with HeadlessRenderer(_factory(sound=False), 16, 9) as renderer:
        renderer.render_video(1.0, 1.2, 10, str(out), run_up=0.5)
    from PIL import Image

    with Image.open(out) as gif:
        assert gif.n_frames == 2  # 1.2 s - 1.0 s at 10 fps; the 5 run-up frames are not written


def test_gif_export_needs_no_ffmpeg_and_leaves_no_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    out = tmp_path / "loop.gif"
    with HeadlessRenderer(_factory(sound=False), 16, 9) as renderer:
        renderer.render_video(0.0, 0.3, 10, str(out))
    assert out.is_file()
    assert not (tmp_path / "loop.gif.partial").exists()


def test_missing_ffmpeg_exits_10_and_writes_nothing(tmp_path: Path) -> None:
    empty_bin = tmp_path / "bin"
    empty_bin.mkdir()
    out = tmp_path / "none.mp4"
    env = {**os.environ, "PATH": str(empty_bin), "PYTHONPATH": str(Path(headless.__file__).parents[2])}
    env.update(LIBGL_ALWAYS_SOFTWARE="1", OBLIQUE_REQUIRE_GPU="1")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "oblique.cli",
            "render",
            "projects.demo.demo_audio_file",
            "--audio",
            "test:click120",
            "--width",
            "64",
            "--height",
            "36",
            "--duration",
            "0.2",
            "--fps",
            "10",
            "--output",
            str(out),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == ExitCode.MISSING_DEPENDENCY == 10, result.stderr
    assert "ffmpeg" in result.stderr and "install" in result.stderr.lower()
    assert list(tmp_path.iterdir()) == [empty_bin]


FAKE_FFMPEG = """#!/bin/sh
# Writes a partial file, complains, and exits 1 without reading its input.
for last in "$@"; do :; done
printf 'partial' > "$last"
echo "fake encoder: refusing to encode" >&2
exit 1
"""


def test_encoder_failure_leaves_no_output_and_no_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    fake = bin_dir / "ffmpeg"
    fake.write_text(FAKE_FFMPEG)
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    out = tmp_path / "broken.mp4"
    with HeadlessRenderer(_factory(sound=False), 64, 36) as renderer, pytest.raises(CliError) as err:
        renderer.render_video(0.0, 0.5, 30, str(out))
    assert (err.value.code, err.value.exit_code) == ("EXPORT_FAILED", ExitCode.IO)
    assert "refusing to encode" in err.value.cause
    assert not out.exists()
    assert not (tmp_path / "broken.mp4.partial").exists()


@needs_ffmpeg
def test_patch_error_mid_render_keeps_old_output(tmp_path: Path) -> None:
    out = tmp_path / "keep.mp4"
    out.write_bytes(b"previous export")
    with HeadlessRenderer(_factory(sound=False, fail_after=0.1), 64, 36) as renderer:
        with pytest.raises(RuntimeError, match="patch failed on purpose"):
            renderer.render_video(0.0, 1.0, 30, str(out))
    assert out.read_bytes() == b"previous export"
    assert not (tmp_path / "keep.mp4.partial").exists()


@needs_ffmpeg
def test_keyboard_interrupt_mid_render_leaves_nothing(tmp_path: Path) -> None:
    out = tmp_path / "interrupted.mp4"
    module = VisualNoiseModule(VisualNoiseParams(width=64, height=36))

    def tick(t: float) -> VisualNoiseModule:
        if t > 0.1:
            raise KeyboardInterrupt
        return module

    with HeadlessRenderer(ObliquePatch(tick_callback=tick), 64, 36) as renderer:
        with pytest.raises(KeyboardInterrupt):
            renderer.render_video(0.0, 1.0, 30, str(out))
    assert not out.exists()
    assert not (tmp_path / "interrupted.mp4.partial").exists()


@needs_ffmpeg
def test_soundtrack_clicks_are_in_sync_with_the_picture_clock(tmp_path: Path) -> None:
    out = tmp_path / "click.mp4"
    with HeadlessRenderer(_factory(), 64, 36, audio="test:click120") as renderer:
        renderer.render_video(0.0, 2.0, 30, str(out))

    wav = tmp_path / "decoded.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(out), "-vn", "-ac", "1", "-f", "wav", str(wav)],
        check=True,
    )
    samples, rate = sf.read(str(wav), dtype="float32")
    envelope = np.abs(samples)
    onsets = []
    for k in range(4):  # clicks at 0, 0.5, 1.0 and 1.5 s
        lo = int((k * 0.5 - 0.05) * rate)
        hi = int((k * 0.5 + 0.15) * rate)
        window = envelope[max(lo, 0) : hi]
        peak = window.max()
        first = int(np.argmax(window >= 0.5 * peak))
        onsets.append((max(lo, 0) + first) / rate)
    for k, onset in enumerate(onsets):
        assert abs(onset - k * 0.5) <= 0.010, f"click {k} at {onset:.4f}s, expected {k * 0.5:.3f}s"
