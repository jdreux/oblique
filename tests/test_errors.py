"""Every failure an author can cause names the file and line to fix."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import moderngl
import pytest

from oblique import cli
from oblique.core import renderer
from oblique.core.errors import CliError, ExitCode, ObliqueError, collect_warnings, format_error
from oblique.core.patch_loader import load_patch, parse_patch_reference, unload_patch
from oblique.core.shader_preprocessor import compile_error, preprocess_shader
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.modules.core.media_module import MediaModule, MediaParams
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[1]

PATCH = """\
from oblique import ObliquePatch


def oblique_patch(width: int, height: int) -> ObliquePatch:
    return ObliquePatch(tick_callback=lambda t: None)
"""


def write(path: Path, text: str) -> str:
    path.write_text(text)
    return str(path)


def failure(ref: str) -> ObliqueError:
    with pytest.raises(ObliqueError) as caught:
        load_patch(ref, 8, 8)
    return caught.value


def oblique(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "oblique.cli", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("PATCH_NOT_FOUND", 2),
        ("PATCH_IMPORT_FAILED", 60),
        ("SHADER_COMPILE", 60),
        ("UNIFORM_MISSING", 60),
        ("MEDIA_NOT_FOUND", 40),
        ("EXPORT_FAILED", 40),
        ("AUDIO_DEVICE_NOT_FOUND", 20),
        ("GL_CONTEXT_UNAVAILABLE", 30),
        ("FFMPEG_MISSING", 10),
        ("PARAM_UNKNOWN", 2),
        ("MODULE_UNKNOWN", 2),
        ("AUDIO_SOURCE_INVALID", 2),
        ("INTERNAL", 50),
    ],
)
def test_codes_map_to_exit_codes(code, status):
    assert ObliqueError(code, "m").exit_code == status


def test_cli_error_is_an_oblique_error():
    err = CliError("cause", "hint", ExitCode.IO)
    assert isinstance(err, ObliqueError)
    assert (err.cause, err.exit_code, err.to_dict()["code"]) == ("cause", 40, "IO_ERROR")


def test_syntax_error_reports_the_file_and_line(tmp_path):
    source = "from oblique import ObliquePatch\n\n\ndef oblique_patch(w, h):\n    a = 1\n"
    path = write(tmp_path / "broken.py", source + "    b = 2\n    c = = 3\n")

    err = failure(path)

    assert (err.code, err.file, err.line) == ("PATCH_IMPORT_FAILED", path, 7)


def test_an_import_error_reports_the_line_of_the_patch(tmp_path):
    path = write(tmp_path / "lost.py", "import os\nimport no_such_dependency\n")

    err = failure(path)

    assert (err.code, err.file, err.line) == ("PATCH_IMPORT_FAILED", path, 2)


def test_a_missing_dependency_of_a_module_is_an_import_failure(tmp_path, monkeypatch):
    path = write(tmp_path / "a1_needs.py", "\nimport no_such_dependency\n")
    monkeypatch.syspath_prepend(str(tmp_path))

    err = failure("a1_needs")

    assert (err.code, err.file, err.line) == ("PATCH_IMPORT_FAILED", path, 2)
    assert failure("a1_no_such_patch").code == "PATCH_NOT_FOUND"


def test_a_missing_factory_lists_what_the_module_has(tmp_path):
    path = write(tmp_path / "other.py", PATCH.replace("def oblique_patch", "def build"))

    err = failure(path)

    assert (err.code, err.file, err.details["callables"]) == ("PATCH_FACTORY_MISSING", path, ["build"])
    assert "build" in err.message
    assert load_patch(f"{path}:build", 8, 8).file == Path(path)


def test_a_factory_that_raises_reports_the_line(tmp_path):
    path = write(
        tmp_path / "raises.py",
        "def helper():\n    raise ValueError('no')\n\n\ndef oblique_patch(w, h):\n    helper()\n",
    )

    err = failure(path)

    assert (err.code, err.file, err.line) == ("PATCH_FACTORY_FAILED", path, 2)


def test_a_factory_with_the_wrong_signature_points_at_its_definition(tmp_path):
    path = write(tmp_path / "signature.py", "\ndef oblique_patch():\n    pass\n")

    err = failure(path)

    assert (err.code, err.file, err.line) == ("PATCH_FACTORY_FAILED", path, 2)


def test_a_file_patch_has_a_stable_name_and_reloads(tmp_path):
    path = write(tmp_path / "again.py", PATCH + "\nVALUE = 1\n")
    name = parse_patch_reference(path).module_name
    script = f"from oblique.core.patch_loader import parse_patch_reference as p; print(p({path!r}).module_name)"
    other = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=ROOT, check=True)
    assert other.stdout.strip() == name

    assert load_patch(path, 8, 8).module.VALUE == 1
    write(Path(path), PATCH + "\nVALUE = 2\n")  # same size, within the same second
    unload_patch(path)
    assert load_patch(path, 8, 8).module.VALUE == 2


def shader_with_a_bad_include(tmp_path: Path) -> tuple[str, str]:
    top = write(
        tmp_path / "top.frag",
        '#version 330 core\n#include "common.glsl"\n\n\nout vec4 color;\nvoid main() { color = vec4(shade()); }\n',
    )
    included = write(
        tmp_path / "common.glsl",
        "// shared\n\nfloat shade() {\n    return missing;\n}\n",
    )
    return top, included


def test_the_line_map_follows_includes(tmp_path):
    top, included = shader_with_a_bad_include(tmp_path)

    shader = preprocess_shader(top)

    lines = shader.source.split("\n")
    assert len(lines) == len(shader.line_map)
    assert shader.files == [top, included]
    for text, (file, line) in zip(lines, shader.line_map, strict=True):
        if text.strip():
            assert Path(file).read_text().split("\n")[line - 1] == text


MESA = "GLSL Compiler failed\n\nfragment_shader\n===============\n0:{n}(12): error: `missing' undeclared\n\n"
APPLE = (
    "GLSL Compiler failed\n\nfragment_shader\n===============\nERROR: 0:{n}: Use of undeclared identifier 'missing'\n\n"
)


@pytest.mark.parametrize("log", [MESA, APPLE], ids=["mesa", "apple"])
def test_a_compile_error_in_an_include_names_the_include(tmp_path, log):
    top, included = shader_with_a_bad_include(tmp_path)
    shader = preprocess_shader(top)
    number = next(i for i, text in enumerate(shader.source.split("\n"), 1) if "return" in text)

    err = compile_error(log.format(n=number), shader)

    assert (err.code, err.file, err.line) == ("SHADER_COMPILE", included, 4)
    assert "missing" in err.message
    assert err.details["shader"] == top


def test_the_real_driver_error_is_mapped_back(tmp_path):
    top, included = shader_with_a_bad_include(tmp_path)
    ctx = create_gpu_context()
    try:
        with pytest.raises(ObliqueError) as caught:
            renderer.render_fullscreen_quad(ctx, top, {})
    finally:
        ctx.release()

    assert (caught.value.code, caught.value.file, caught.value.line) == ("SHADER_COMPILE", included, 4)


def test_a_missing_include_names_the_including_line(tmp_path):
    top = write(tmp_path / "top.frag", '#version 330 core\n\n#include "nowhere.glsl"\n')

    with pytest.raises(ObliqueError) as caught:
        preprocess_shader(top)

    err = caught.value
    assert (err.code, err.file, err.line) == ("SHADER_INCLUDE_MISSING", top, 3)


@pytest.fixture
def gl():
    ctx: moderngl.Context = create_gpu_context()
    yield ctx
    renderer.cleanup_shader_cache()
    renderer.set_debug_mode(False)
    ctx.release()


def test_a_broken_include_during_hot_reload_keeps_the_last_good_shader(tmp_path, gl):
    path = tmp_path / "live.frag"
    good = "#version 330 core\nout vec4 c;\nvoid main() { c = vec4(1.0); }\n"
    write(path, good)
    renderer.set_ctx(gl)
    first, _, _ = renderer.render_fullscreen_quad(gl, str(path), {})

    write(path, good + '#include "nowhere.glsl"\n')
    count, errors = renderer.recompile_changed_shaders()
    second, _, _ = renderer.render_fullscreen_quad(gl, str(path), {})

    assert second is first
    assert (count, errors[0].code, errors[0].file, errors[0].line) == (1, "SHADER_INCLUDE_MISSING", str(path), 4)

    write(tmp_path / "nowhere.glsl", "// here now\n")
    assert renderer.recompile_changed_shaders() == (1, [])


def test_uniform_mismatches_are_coded_warnings(tmp_path, gl):
    path = write(
        tmp_path / "u.frag",
        "#version 330 core\nuniform float u_wanted;\nout vec4 c;\nvoid main() { c = vec4(u_wanted); }\n",
    )
    renderer.set_debug_mode(True)

    with collect_warnings() as found:
        for _ in range(2):
            renderer.render_fullscreen_quad(gl, path, {"u_unused": 1.0}, "SomeModule")

    assert [w.code for w in found] == ["UNIFORM_EXTRA", "UNIFORM_MISSING"]
    assert all(w.file == path and w.details["module"] == "SomeModule" for w in found)
    assert format_error(found[0], "warning").startswith("warning[UNIFORM_EXTRA]: SomeModule")


@pytest.mark.parametrize(
    "open_missing",
    [
        lambda: AudioFileInput("nowhere.wav"),
        lambda: MediaModule(MediaParams(width=8, height=8, file_path="nowhere.png")),
    ],
    ids=["audio", "media"],
)
def test_a_missing_media_file_gives_the_path_and_working_directory(tmp_path, monkeypatch, open_missing):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ObliqueError) as caught:
        open_missing()

    err = caught.value
    assert err.code == "MEDIA_NOT_FOUND"
    assert isinstance(err, FileNotFoundError)
    assert err.details["cwd"] == str(tmp_path)
    assert str(tmp_path / err.details["path"]) in err.message


def test_a_missing_media_file_in_a_factory_names_the_patch_line(tmp_path):
    path = write(
        tmp_path / "media.py",
        "from oblique import AudioFileInput\n\n\ndef oblique_patch(w, h):\n    return AudioFileInput('nowhere.wav')\n",
    )

    err = failure(path)

    assert (err.code, err.file, err.line) == ("MEDIA_NOT_FOUND", path, 5)


def test_json_prints_one_envelope_and_exits_2(tmp_path):
    done = oblique("render", "nope.py", "--json", cwd=tmp_path)

    assert done.returncode == 2
    envelope = json.loads(done.stdout)
    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "PATCH_NOT_FOUND"
    assert set(envelope["error"]) == {"code", "message", "hint", "file", "line", "details"}


def test_patch_chatter_stays_off_standard_output(tmp_path):
    write(tmp_path / "noisy.py", "print('hello')\nraise ValueError('no')\n")

    done = oblique("--json", "render", "noisy.py", "--inspect", cwd=tmp_path)

    assert done.returncode == 60
    assert json.loads(done.stdout)["error"]["line"] == 2
    assert "hello" in done.stderr


def test_text_errors_go_to_standard_error(tmp_path):
    write(tmp_path / "bad.py", "raise ValueError('no')\n")

    done = oblique("render", "bad.py", "--inspect", cwd=tmp_path)

    assert (done.returncode, done.stdout) == (60, "")
    first, second, third = done.stderr.splitlines()
    assert first.startswith("error[PATCH_IMPORT_FAILED]: ")
    assert second == f"at {tmp_path / 'bad.py'}:1"
    assert third.startswith("hint: ")


@pytest.mark.parametrize("debug", [False, True])
def test_an_unexpected_exception_is_internal_with_a_traceback_only_under_debug(monkeypatch, capsys, debug):
    def explode() -> None:
        raise KeyError("surprise")

    monkeypatch.setattr("oblique.core.registry.discover_modules", explode)

    status = cli.main(["list-modules", *(["--debug"] if debug else [])])

    captured = capsys.readouterr()
    assert status == ExitCode.INTERNAL
    assert captured.err.count("error[INTERNAL]: KeyError") == 1
    assert ("Traceback" in captured.err) is debug
