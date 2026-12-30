"""The command line: parsing, dispatch and printing."""

import json
import sys
from pathlib import Path

import pytest

from oblique import cli, launch
from oblique.core.errors import ExitCode, ObliqueError
from oblique.toolkit.registry import all_commands
from tests.conftest import create_gpu_context

PATCH = "projects.demo.demo_audio_file"
CHAIN = str(Path(__file__).parent / "reference_patches/ref_chain.py")
SMALL = ("--width", "64", "--height", "36")
OPTIONS = {
    "width": 800,
    "height": 600,
    "fps": 60,
    "monitor": None,
    "hot_reload_shaders": False,
    "log_level": "INFO",
    "log_file": None,
}


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def rendered(monkeypatch):
    """Replace the two render tools and record their calls."""
    render = next(command.func for command in all_commands() if command.name == "render")
    calls: list[tuple[str, dict]] = []

    class Rendered:
        inspecting = False

        def to_dict(self) -> dict:
            return {}

        def summary(self) -> str:
            return "done"

    for name in ("render_frame", "render_video"):

        def record(name=name, **arguments):
            calls.append((name, arguments))
            return Rendered()

        monkeypatch.setitem(render.__globals__, name, record)
    return calls


@pytest.mark.parametrize("arguments", [[], [PATCH, "--hot-reload-python"]])
def test_start_refuses(arguments, capsys) -> None:
    assert cli.main(["start", *arguments, "--dry-run"]) == ExitCode.USAGE
    assert "error[USAGE_ERROR]" in capsys.readouterr().err


def test_start_takes_one_patch(capsys) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["start", PATCH, "extra", "--dry-run"])
    assert stopped.value.code == ExitCode.USAGE
    assert "unrecognized arguments: extra" in capsys.readouterr().err


def test_plan_start_requires_a_patch() -> None:
    with pytest.raises(ObliqueError) as err:
        launch.plan_start(None, hot_reload_python=False, **OPTIONS)
    assert err.value.exit_code == ExitCode.USAGE


def test_start_dry_run_prints_the_plan(capsys) -> None:
    assert cli.main(["start", PATCH, "--width", "640", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"Patch: {PATCH}" in out and "Window: 640x600 @ 60 fps" in out

    assert cli.main(["start", PATCH, "--dry-run", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["patch"] == PATCH and result["hot_reload_python"] is False


def test_values_for_a_window(tmp_path, capsys) -> None:
    (tmp_path / "look.json").write_text('{"level.gamma": 2, "level.contrast": 0.1}')
    options = ["--params", str(tmp_path / "look.json"), "--set", "level.contrast=1.5"]
    expected = {"level.gamma": 2.0, "level.contrast": 1.5}
    for command in ("start", "live"):
        assert cli.main([command, CHAIN, *options, "--dry-run", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["result"]["values"] == expected


@pytest.mark.parametrize("command", ["start", "live"])
def test_vsync_is_on_unless_turned_off(command, capsys) -> None:
    assert cli.build_parser().parse_args([command, PATCH]).vsync is True
    assert cli.main([command, PATCH, "--no-vsync", "--dry-run"]) == 0
    assert "vsync off" in capsys.readouterr().out


def test_live_without_a_patch_makes_the_sandbox(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("OBLIQUE_REPL_DIR", str(tmp_path / "sandbox"))
    monkeypatch.setattr("sys.path", sys.path[:])  # the command adds the sandbox to it

    assert cli.main(["live", "--dry-run"]) == 0
    assert "repl_patch:temp_patch" in capsys.readouterr().out

    assert (tmp_path / "sandbox/repl_patch.py").is_file()


def test_live_runs_with_its_options(monkeypatch) -> None:
    from types import SimpleNamespace

    from oblique.control.show import Show
    from oblique.core import oblique_engine

    windows: list[dict] = []
    runs: list[dict] = []
    monkeypatch.setattr(oblique_engine, "startup_render_size", lambda *args: (64, 36))
    monkeypatch.setattr(oblique_engine, "ObliqueEngine", lambda **options: windows.append(options))
    monkeypatch.setattr(Show, "load", lambda self, size, values, preset: SimpleNamespace(patch=self.patch))
    monkeypatch.setattr(Show, "run", lambda self, engine, **options: runs.append(options))
    monkeypatch.setattr(launch, "configure_logging", lambda *args, **options: None)

    assert cli.main(["live", CHAIN, "--no-hot-reload-shaders", "--monitor", "1", "--no-vsync"]) == 0

    assert windows[0]["patch"] == f"{CHAIN}:oblique_patch"
    assert windows[0]["monitor"] == 1 and windows[0]["vsync"] is False
    assert runs == [{"python": True, "shaders": False}]


@pytest.mark.parametrize(
    "arguments",
    [
        ["--duration", "1", "--frames", "10"],
        ["--frames", "2", "--fps", "0"],
        ["--frames", "0"],
        ["--start", "1"],
        ["--start", "1", "--t", "1", "--frames", "2"],
        ["--duration", "-1"],
        ["--warmup", "-1"],
    ],
)
def test_render_refuses(arguments, capsys, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["render", CHAIN, *arguments]) == ExitCode.USAGE
    assert "error[USAGE_ERROR]" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_render_video_length_from_frames(rendered) -> None:
    assert cli.main(["render", PATCH, "--t", "1.5", "--output", "out.mp4", "--frames", "10", "--fps", "20"]) == 0

    ((name, arguments),) = rendered
    assert name == "render_video"
    assert (arguments["start"], arguments["duration"], arguments["fps"]) == (1.5, 0.5, 20)
    assert (arguments["output"], arguments["sound"], arguments["save"]) == ("out.mp4", True, True)


@pytest.mark.parametrize(
    ("arguments", "tool", "expected"),
    [
        ([], "render_frame", {"t": 0.0, "save": True}),
        (["--inspect"], "render_frame", {"save": False}),
        (["--t", "2", "--output", "a.png", "--inspect"], "render_frame", {"t": 2.0, "output": "a.png", "save": True}),
        (["--frames", "3", "--inspect"], "render_video", {"save": False, "metrics": True}),
        (["--frames", "3", "--output", "a.gif", "--no-audio"], "render_video", {"sound": False, "save": True}),
        (["--start", "4", "--frames", "3", "--output-dir", "d"], "render_video", {"start": 4.0, "format": "png"}),
        (["--output-dir", "d"], "render_video", {"format": "png", "out_dir": "d"}),
        (["--start", "4", "--frames", "3", "--output", "a.png"], "render_frame", {"t": 4.0}),
        (["--duration", "3"], "render_video", {"format": "mp4", "duration": 3.0, "output": None}),
    ],
)
def test_render_picks_the_tool(rendered, arguments, tool, expected) -> None:
    assert cli.main(["render", PATCH, *arguments]) == 0

    ((name, given),) = rendered
    assert name == tool
    assert {key: given[key] for key in expected} == expected


def test_inspect_prints_only_the_metrics(require_gpu, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    assert cli.main(["render", CHAIN, *SMALL, "--warmup", "0", "--inspect"]) == 0
    single = json.loads(capsys.readouterr().out)
    assert single["width"] == 64 and "mean_motion" not in single
    assert not list(tmp_path.iterdir())

    assert cli.main(["render", CHAIN, *SMALL, "--frames", "3", "--output-dir", "d", "--inspect"]) == 0
    assert len(json.loads(capsys.readouterr().out)["motion_profile"]) == 2
    assert len(list((tmp_path / "d").iterdir())) == 3


def test_parser_supports_module_registry_commands() -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["list-modules", "--json", "--tag", "feedback", "--category", "effects"])
    assert args.command == "list-modules"
    assert args.json is True
    assert args.tag == ["feedback"]
    assert args.category == "effects"

    describe_args = parser.parse_args(["describe", "FeedbackModule", "--json"])
    assert describe_args.command == "describe"
    assert describe_args.module_name == "FeedbackModule"
    assert describe_args.json is True


def test_parser_supports_debug_flags() -> None:
    parser = cli.build_parser()
    start_args = parser.parse_args(["start", PATCH, "--debug"])
    assert start_args.command == "start"
    assert start_args.debug is True

    render_args = parser.parse_args(["render", PATCH, "--debug", "--inspect"])
    assert render_args.command == "render"
    assert render_args.debug is True


def test_list_modules_text_and_json(capsys) -> None:
    assert cli.main(["list-modules", "--tag", "feedback", "--json"]) == 0
    modules = json.loads(capsys.readouterr().out)["result"]["modules"]
    assert "FeedbackModule" in [module["name"] for module in modules]

    assert cli.main(["list-modules", "--tag", "feedback"]) == 0
    assert "FeedbackModule" in capsys.readouterr().out

    assert cli.main(["list-modules", "--tag", "no-such-tag"]) == 0
    assert capsys.readouterr().out == "No modules found.\n"


def test_describe(capsys) -> None:
    assert cli.main(["describe", "FeedbackModule"]) == 0
    assert "  - feedback_strength: " in capsys.readouterr().out

    assert cli.main(["describe", "UnknownModule"]) == ExitCode.USAGE
    assert "unknown module" in capsys.readouterr().err


def test_debug_reports_uniform_mismatches_and_is_switched_off_again(require_gpu, tmp_path, capsys) -> None:
    from oblique.core import renderer

    command = [
        "render",
        "tests/check_fixtures/uniform_extra.py",
        *SMALL,
        "--warmup",
        "0",
        "--inspect",
        "--json",
        "--audio",
        "test:groove",
    ]

    assert cli.main([*command, "--debug"]) == 0
    warnings = json.loads(capsys.readouterr().out)["warnings"]
    assert {warning["code"] for warning in warnings} == {"UNIFORM_EXTRA"}
    assert renderer._debug_mode is False

    assert cli.main(command) == 0
    assert json.loads(capsys.readouterr().out)["warnings"] == []


def test_device_lists(monkeypatch, capsys) -> None:
    import mido
    import sounddevice

    card = {"name": "Card", "max_input_channels": 2, "max_output_channels": 0}
    monkeypatch.setattr(sounddevice, "query_devices", lambda: [{"name": "Nothing"}, card])
    monkeypatch.setattr(mido, "get_input_names", lambda: ["Keys"])
    monkeypatch.setattr(mido, "get_output_names", lambda: [])

    assert cli.main(["list-devices", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["audio"] == [{"id": 1, "name": "Card", "inputs": 2, "outputs": 0, "machine": None}]
    assert result["midi"] == [{"name": "Keys", "input": True, "output": False}]

    assert cli.main(["list-devices"]) == 0
    out = capsys.readouterr().out
    assert "ID  Name  In  Out" in out and "Keys  yes    -" in out
