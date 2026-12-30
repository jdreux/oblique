"""The real tools: each command prints what its function returns, and calls in a session share a context."""

import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from oblique import cli
from oblique.core import catalog, renderer
from oblique.core.errors import ObliqueError
from oblique.core.registry import discover_modules
from oblique.toolkit import all_tools, bench, describe_module, list_params, profile, render_frame, render_video, session
from oblique.toolkit.registry import command_line
from tests.conftest import create_gpu_context

ROOT = Path(__file__).resolve().parents[2]
CHAIN = str(ROOT / "tests/reference_patches/ref_chain.py")
AUDIO = str(ROOT / "tests/reference_patches/ref_audio.py")
SMALL = {"width": 64, "height": 36}

# One call per tool. A new tool needs an entry.
EXAMPLES = {
    "bench": {"patch": CHAIN, "size": "64x36", "frames": 2, "warmup": 1},
    "catalog": {"out_dir": "catalog"},
    "check_patch": {"patch": AUDIO, "duration": 0.2, "fps": 10, **SMALL},
    "compare": {"a": CHAIN, "b": CHAIN, "duration": 0.2, "set_b": {"level.contrast": 2.0}, "out_dir": "cmp", **SMALL},
    "contact_sheet": {"patch": AUDIO, "duration": 0.5, "bursts": ["0.1"], "out_dir": "sheet", **SMALL},
    "critique": {"patch": CHAIN, "duration": 0.5, "out_dir": "critique", **SMALL},
    "describe_module": {"module_name": "FeedbackModule"},
    "light_path": {"patch": AUDIO, "t": 0.2, "out_dir": "path", **SMALL},
    "list_machines": {"machine": "tonverk"},
    "list_modules": {"tag": ["audio-reactive"], "category": "effects"},
    "list_params": {"patch": CHAIN},
    "profile": {"patch": AUDIO, "duration": 0.05, **SMALL},
    "render_frame": {
        "patch": CHAIN,
        "t": 1.0,
        "audio": "test:groove",
        "output": "out.png",
        "set": {"level.contrast": 2.0, "composite.mix": 0.25},
        **SMALL,
    },
    "render_video": {"patch": AUDIO, "start": 1.0, "duration": 0.2, "output": "out.gif", **SMALL},
    "sketchbook": {"patch": CHAIN},
    "note": {"patch": "mine/patch.py", "text": "colder"},
    "take_save": {"patch": "mine/patch.py", "note": "first", "t": 0.1, **SMALL},
    "take_restore": {"patch": "mine/patch.py", "number": 1},
    "variations": {
        "patch": CHAIN,
        "options": ["hard: level.contrast=2", f"same: {CHAIN}"],
        "duration": 0.2,
        "columns": 2,
        "out_dir": "variations",
        **SMALL,
    },
    "scaffold": {"kind": "patch", "name": "parity_probe", "template": "audio"},
}
# Results that differ between two runs of the same call.
_MEASURED = ("frame_ms", "fps", "cpu_ms", "cpu")

SHADER = '#version 330 core\n#include "part.glsl"\nout vec4 color;\nvoid main() { color = vec4(LEVEL, 0, 0, 1); }\n'
PATCH = """\
from pathlib import Path
from oblique import BaseAVModule, BaseAVParams, ObliquePatch

class Plain(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("plain.frag"))
    def prepare_uniforms(self, t):
        return {}

def oblique_patch(width, height):
    module = Plain(BaseAVParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: module)
"""


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def workdir(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def plain(workdir) -> Path:
    (workdir / "part.glsl").write_text("#define LEVEL 0.5\n")
    (workdir / "plain.frag").write_text(SHADER)
    (workdir / "patch.py").write_text(PATCH)
    return workdir / "patch.py"


def red(patch: Path) -> float:
    return render_frame(patch=str(patch), save=False, warmup=0.0, **SMALL).metrics["mean_color_rgb"][0]


def own_patch(folder: Path) -> None:
    """A patch in *folder* that may be written to, with one take."""
    from oblique.core import sketchbook

    (folder / "mine").mkdir()
    patch = Path(shutil.copy(CHAIN, folder / "mine/patch.py"))
    sketchbook.save_take(patch, sketchbook.own_files(patch, []), {}, "before")


def steady(result: dict) -> dict:
    if "entry" in result:  # of the journal
        return {"entry": {key: value for key, value in result["entry"].items() if key not in ("id", "created")}}
    if "picture" in result and "number" in result:  # a new take each time
        return {key: value for key, value in result.items() if key not in ("number", "path", "picture")}
    if "patches" in result:
        runs = result["patches"].items()
        patches = {name: {key: run[key] for key in run if key not in _MEASURED} for name, run in runs}
        return {**result, "patches": patches}
    if "stats" in result:
        stats = {key: value for key, value in result["stats"].items() if not key.startswith("frame_ms")}
        findings = [each for each in result.get("findings", ()) if each["code"] != "SLOW"]  # a time, on a GPU only
        return {**result, "stats": stats, **({"findings": findings} if "findings" in result else {})}
    if "passes" in result:  # a profile: the times differ, and with them the order of the passes
        rows = [{key: row[key] for key in row if key != "gpu_ms"} for row in result["passes"]]
        rest = {key: result[key] for key in result if key not in _MEASURED}
        return {**rest, "passes": sorted(rows, key=str)}
    return result


# The live_* tools have no command; test_mcp_live.py covers them.
@pytest.mark.parametrize("spec", [spec for spec in all_tools() if spec.cli], ids=lambda spec: spec.name)
def test_command_and_function_agree(spec, require_gpu, workdir, capsys, monkeypatch):
    assert spec.name in EXAMPLES, "add an example call of the new tool to EXAMPLES"
    if spec.name == "catalog":  # test_catalog.py builds all of it
        few = [found for name, found in discover_modules().items() if name in ("DebugModule", "LevelModule")]
        monkeypatch.setattr(catalog, "module_specs", lambda: few)
    arguments = EXAMPLES[spec.name]
    own_patch(workdir)

    assert cli.main([*command_line(spec, arguments), "--json"]) == 0
    envelope = json.loads(capsys.readouterr().out)

    assert envelope["ok"] is True and envelope["warnings"] == []
    if spec.name == "scaffold":  # it never overwrites, so the function call starts from no files
        shutil.rmtree(Path("projects") / arguments["name"], ignore_errors=True)
    assert steady(envelope["result"]) == steady(spec.func(**arguments).to_dict())


def test_tools_command_lists_the_table_with_valid_schemas(capsys):
    assert cli.main(["tools", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["result"]["tools"]

    assert [entry["name"] for entry in listed] == [spec.name for spec in all_tools()]
    for entry in listed:
        schema = entry["params_schema"]
        assert entry["summary"] and schema["type"] == "object"
        assert set(schema["required"]) <= set(schema["properties"])
        for name, prop in schema["properties"].items():
            assert prop["description"], name
            kinds = prop["type"] if isinstance(prop["type"], list) else [prop["type"]]
            assert set(kinds) <= {"string", "integer", "number", "boolean", "array", "object", "null"}, name
            assert ("default" in prop) is (name not in schema["required"]), name


def test_the_command_line_loads_no_graphics_audio_or_renderer():
    code = (
        "import sys, oblique.cli\n"
        "oblique.cli.build_parser()\n"
        "heavy = {'moderngl', 'glfw', 'numpy', 'sounddevice', 'PIL', 'oblique.core.headless_renderer'}\n"
        "assert not heavy & set(sys.modules), heavy & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)
    source = (ROOT / "oblique/cli.py").read_text(encoding="utf-8")
    assert "moderngl" not in source and "HeadlessRenderer" not in source


def test_every_command_line_in_claude_md_parses():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    lines = re.findall(r"^oblique (.+)$", text, re.MULTILINE)
    assert len(lines) > 20

    for line in lines:
        cli.build_parser().parse_args(shlex.split(line, comments=True))


def test_files_go_into_a_new_folder_per_run(require_gpu, workdir):
    first, second = (render_frame(patch=CHAIN, warmup=0.0, **SMALL) for _ in range(2))

    for result in (first, second):
        path = Path(result.path)
        assert path.is_absolute() and path.parents[1] == workdir / ".oblique/out/render_frame"
        assert Image.open(path).size == (64, 36)
    assert first.path != second.path


def test_a_png_sequence(require_gpu, workdir):
    result = render_video(patch=CHAIN, duration=0.1, format="png", out_dir="frames", metrics=True, **SMALL)

    assert Path(result.path) == workdir / "frames"
    assert len(list((workdir / "frames").glob("frame_*.png"))) == result.frames == 3
    assert result.has_audio is False and "mean_motion" in result.metrics


def test_a_video_has_sound_only_when_the_patch_does(require_gpu, workdir):
    clip = {"duration": 0.2, "fps": 10, **SMALL}

    assert render_video(patch=AUDIO, **clip).has_audio is True
    assert render_video(patch=AUDIO, sound=False, **clip).has_audio is False
    assert render_video(patch=CHAIN, **clip).has_audio is False


def test_seed_reaches_the_frame(require_gpu, workdir):
    patch = PATCH.replace("return {}", 'return {"u_level": float(rng().random())}')
    (workdir / "patch.py").write_text(patch.replace("from pathlib", "from oblique.core.frame import rng\nfrom pathlib"))
    shader = SHADER.replace('#include "part.glsl"', "uniform float u_level;").replace("LEVEL", "u_level")
    (workdir / "plain.frag").write_text(shader)

    levels = [
        render_frame(patch="patch.py", seed=seed, save=False, **SMALL).metrics["mean_color_rgb"] for seed in (1, 1, 2)
    ]

    assert levels[0] == levels[1] != levels[2]


def test_a_session_shares_one_context_and_its_shaders(require_gpu, workdir):
    with session() as outer:
        with session() as inner:
            assert inner is outer
        render_frame(patch=CHAIN, save=False, warmup=0.0, **SMALL)
        ctx, compiled = outer._ctx, dict(renderer._shader_cache)
        again = render_frame(patch=CHAIN, save=False, warmup=0.0, **SMALL)
        bench(**EXAMPLES["bench"])
        assert outer._ctx is ctx and compiled
        assert again.metrics["is_blank"] is False
    assert outer._ctx is None and not renderer._shader_cache


def test_a_session_keeps_compiled_shaders_between_calls(require_gpu, workdir):
    with session():
        render_frame(patch=CHAIN, save=False, warmup=0.0, **SMALL)
        before = {path: entry.program for path, entry in renderer._shader_cache.items()}
        render_frame(patch=CHAIN, save=False, warmup=0.0, **SMALL)
        assert before and all(renderer._shader_cache[path].program is program for path, program in before.items())


def test_a_session_frees_the_textures_of_finished_patches(require_gpu, workdir):
    feedback = str(ROOT / "tests/reference_patches/ref_feedback.py")
    used = []
    with session():
        for _ in range(3):
            render_frame(patch=feedback, save=False, warmup=0.1, **SMALL)
            stats = renderer.target_pool().stats
            used.append((stats.created, stats.alive, stats.bytes))
    created, alive, held = used[0]
    assert created > 0 and (alive, held) == (0, 0)
    assert used == [used[0]] * 3


def test_a_session_sees_edits_to_patch_shader_and_include(require_gpu, plain):
    with session():
        assert red(plain) == pytest.approx(0.5, abs=0.01)

        (plain.parent / "part.glsl").write_text("#define LEVEL 0.25\n")
        assert red(plain) == pytest.approx(0.25, abs=0.01)

        (plain.parent / "plain.frag").write_text(SHADER.replace("LEVEL", "1.0"))
        assert red(plain) == pytest.approx(1.0, abs=0.01)

        plain.write_text("raise ValueError('edited')\n")
        with pytest.raises(ObliqueError) as caught:
            red(plain)
        assert caught.value.code == "PATCH_IMPORT_FAILED"


def test_a_session_reports_a_broken_shader_instead_of_the_last_good_one(require_gpu, plain):
    with session():
        red(plain)
        (plain.parent / "part.glsl").write_text("#define LEVEL nonsense\n")
        with pytest.raises(ObliqueError) as caught:
            red(plain)
        assert caught.value.code == "SHADER_COMPILE"

        (plain.parent / "part.glsl").write_text("#define LEVEL 0.5\n")
        assert red(plain) == pytest.approx(0.5, abs=0.01)


def test_a_patch_that_fails_mid_run_does_not_disturb_a_session(require_gpu, plain):
    with session():
        red(plain)
        plain.write_text(PATCH.replace("return {}", "return 1 / 0"))
        with pytest.raises(ObliqueError) as caught:
            red(plain)
        assert (caught.value.code, caught.value.file, caught.value.line) == ("PATCH_TICK_FAILED", str(plain), 7)

        plain.write_text(PATCH)
        assert red(plain) == pytest.approx(0.5, abs=0.01)


def test_a_context_made_elsewhere_does_not_disturb_a_session(require_gpu, plain):
    with session():
        red(plain)
        other = create_gpu_context()
        assert red(plain) == pytest.approx(0.5, abs=0.01)
        other.release()


@pytest.mark.parametrize(
    "arguments", [{"width": 0}, {"fps": 0}, {"warmup": -1.0}, {"output": "x.mp4"}], ids=lambda value: next(iter(value))
)
def test_bad_values_are_usage_errors(require_gpu, workdir, arguments):
    with pytest.raises(ObliqueError) as caught:
        render_frame(patch=CHAIN, **{**SMALL, "warmup": 0.0, **arguments})
    assert caught.value.code == "USAGE_ERROR"


def test_describe_ignores_case():
    assert describe_module(module_name="feedbackmodule").name == "FeedbackModule"


def test_set_and_params_reach_the_picture(require_gpu, workdir, capsys):
    (workdir / "dark.json").write_text('{"grade.exposure": 0, "umbra.flow": 2}')
    render = ["render", "projects.umbra.patch", "--t", "1", "--width", "64", "--height", "36", "--inspect"]

    def brightest(*options: str) -> float:
        assert cli.main([*render, *options]) == 0
        return json.loads(capsys.readouterr().out)["max_value"]

    assert brightest() > 0.1
    assert brightest("--set", "grade.exposure=0") == 0
    assert brightest("--params", "dark.json") == 0
    assert brightest("--params", "dark.json", "--set", "grade.exposure=1") > 0.1


def test_set_holds_for_every_run_of_a_renderer(require_gpu, workdir):
    clip = {"patch": CHAIN, "duration": 0.1, "format": "gif", "metrics": True, **SMALL}
    still = {"calabi_yau.speed": 0.0, "rotating_cube.speed": 0.0}

    # The metrics are measured in a second run, on a patch built again.
    assert render_video(**clip).metrics["mean_motion"] > 0
    assert render_video(**clip, set=still).metrics["mean_motion"] == 0


def test_a_bad_value_is_reported_with_the_closest_keys(require_gpu, workdir, capsys):
    render = ["render", CHAIN, "--json", "--width", "64", "--height", "36", "--set"]
    assert cli.main([*render, "level.contrats=1"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "PARAM_UNKNOWN" and error["details"]["closest"][0] == "level.contrast"
    assert cli.main([*render, "level.contrast=99"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "PARAM_OUT_OF_RANGE"


def test_umbra_lists_its_values(capsys):
    assert cli.main(["params", "projects.umbra.patch", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["result"]["params"]
    assert len(listed) >= 10
    assert {"umbra.intensity", "grade.exposure"} <= {info["key"] for info in listed}
    assert all(info["min"] < info["max"] and info["doc"] for info in listed)


def test_profile_measures_the_patch_with_its_values_set(require_gpu, workdir):
    def heights(**options) -> dict[str, int]:
        shown = profile(
            patch="projects.umbra.patch", audio="test:groove", duration=0.02, height=180, width=320, **options
        )
        return {row["pass"]: row["height"] for row in shown.passes if row["module"] == "umbra"}

    assert heights() == {"flow": 180, "main": 180}
    assert heights(set={"umbra.sim_height": 90}) == {"flow": 90, "main": 180}


def test_listing_values_needs_no_sound_card(workdir):
    patch = "from oblique import AudioDeviceInput, ObliquePatch\nfrom oblique.modules.utility.debug import *\n"
    patch += "def oblique_patch(width, height):\n    audio = AudioDeviceInput(device_id=99)\n"
    patch += "    return ObliquePatch(tick_callback=lambda t: module, audio_output=audio)\n"
    patch = patch.replace("    return", "    module = DebugModule(DebugParams(number=2.0))\n    return")
    (workdir / "device.py").write_text(patch)
    assert [(info.key, info.value) for info in list_params(patch="device.py").params] == [("debug.number", 2.0)]
