"""``oblique bench``."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from oblique.core import bench, renderer
from oblique.core.errors import CliError, ExitCode
from oblique.inputs.audio import override
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[1]
CHAIN = "tests/reference_patches/ref_chain.py"
RESULT_KEYS = {"frame_ms", "fps", "cpu_ms", "gl_objects_per_frame", "texture_bytes", "renderer"}
SMALL = ("--frames", "3", "--warmup", "2", "--size", "64x36")


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


def oblique_bench(*args: str) -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "oblique.cli", "bench", *args]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=240)


class Texture:
    extra = None


def test_stats_count_a_released_texture_once():
    stats = renderer.RenderStats()
    texture = Texture()
    stats.count_texture(texture, (10, 4), 4, "f4")
    assert (stats.textures_created, stats.texture_bytes) == (1, 640)

    stats.release_texture(texture)
    stats.release_texture(texture)
    assert (stats.textures_created, stats.texture_bytes) == (1, 0)


def test_override_replaces_the_file_an_input_reads():
    silence, click = str(ensure_test_audio("silence")), str(ensure_test_audio("click120"))
    with override(click):
        assert AudioFileInput(silence).file_path == click
    assert AudioFileInput(silence).file_path == silence


def test_resolve_audio():
    assert bench.resolve_audio("patch") is None
    assert bench.resolve_audio("test:click120") == str(ensure_test_audio("click120"))
    for source, code in (("test:nope", ExitCode.USAGE), ("device:x", ExitCode.USAGE), ("no.wav", ExitCode.IO)):
        with pytest.raises(CliError) as caught:
            bench.resolve_audio(source)
        assert caught.value.exit_code == code


def test_parse_size():
    assert bench.parse_size("640x360") == (640, 360)
    for text in ("640", "0x360", "640x-1"):
        with pytest.raises(CliError):
            bench.parse_size(text)


def test_compare_prints_the_change_per_number():
    old = {"patch": "p", "size": "64x36", "fps": 50.0, "frame_ms": {"p50": 20.0}, "gl_objects_per_frame": 0}
    new = {"patch": "p", "size": "64x36", "fps": 60.0, "frame_ms": {"p50": 15.0}, "gl_objects_per_frame": 2}

    text = bench.compare(old, new)

    assert "frame_ms.p50           20.0 -> 15.0  -5 (-25.0%)" in text
    assert "fps                    50.0 -> 60.0  +10 (+20.0%)" in text
    assert "gl_objects_per_frame   0 -> 2  +2\n" in text + "\n"
    assert "note" not in text
    assert "q: only in the new result" in bench.compare(old, {"patches": {"p": new, "q": new}})

    single = bench.compare({"patches": {"p": old, "q": old}}, {**new, "patch": "some/dir/p.py"})
    assert "fps                    50.0 -> 60.0" in single
    assert "only in" not in single


@pytest.mark.parametrize(
    ("args", "code"),
    [
        ((), ExitCode.USAGE),
        ((CHAIN, "--suite"), ExitCode.USAGE),
        ((CHAIN, "--frames", "0"), ExitCode.USAGE),
        ((CHAIN, "--size", "big"), ExitCode.USAGE),
        ((CHAIN, "--compare", "missing.json"), ExitCode.IO),
    ],
)
def test_bad_arguments(args, code):
    completed = oblique_bench(*args)

    assert completed.returncode == code
    assert completed.stdout == ""
    assert completed.stderr.startswith("error[")


def test_json_output_is_one_object_and_compares(require_gpu, tmp_path):
    first = tmp_path / "first.json"
    completed = oblique_bench(CHAIN, *SMALL, "--json", "--output", str(first))
    assert completed.returncode == 0, completed.stderr

    result = json.loads(completed.stdout)["result"]["patches"]["ref_chain"]
    assert RESULT_KEYS <= result.keys()
    assert result == json.loads(first.read_text())
    assert set(result["frame_ms"]) == {"p50", "p95", "p99", "max"}
    assert set(result["cpu_ms"]) == {"tick", "render"}
    # Each frame makes new framebuffers, while the cached textures are reused after warm-up.
    assert result["gl_objects_per_frame"] == 5
    assert result["texture_bytes"] == 5 * 64 * 36 * 16

    # What --json prints can be compared with too.
    printed = tmp_path / "printed.json"
    printed.write_text(completed.stdout)
    for old in (first, printed):
        again = oblique_bench(CHAIN, *SMALL, "--json", "--compare", str(old))
        assert again.returncode == 0, again.stderr
        assert "frame_ms.p50" in json.loads(again.stdout)["result"]["comparison"]


def test_suite_writes_one_file(require_gpu, tmp_path):
    output = tmp_path / "suite.json"

    completed = oblique_bench("--suite", "--frames", "1", "--warmup", "1", "--size", "64x36", "--output", str(output))

    assert completed.returncode == 0, completed.stderr
    patches = json.loads(output.read_text())["patches"]
    assert len(patches) == 8 and "projects.umbra.patch" in patches
    assert all(RESULT_KEYS <= run.keys() for run in patches.values())


def test_committed_baseline_covers_the_suite():
    baseline = bench.load_result(str(ROOT / "docs/bench/baseline-llvmpipe.json"))

    assert set(baseline["patches"]) == set(bench.suite_patches())
