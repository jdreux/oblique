"""``oblique mcp``, driven by the SDK's client over stdio, against what the commands print."""

import asyncio
import base64
import contextlib
import io
import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from PIL import Image

from oblique import cli, mcp_server
from oblique.core import catalog
from oblique.core.errors import ObliqueError
from oblique.core.registry import discover_modules
from oblique.toolkit import all_tools
from oblique.toolkit.registry import command_line
from tests.conftest import create_gpu_context
from tests.toolkit.test_toolkit_tools import AUDIO, CHAIN, EXAMPLES, PATCH, ROOT, SHADER, SMALL, own_patch, steady

# The server of a test builds a catalogue of two modules: test_catalog.py builds all of it.
FEW = ("DebugModule", "LevelModule")
SERVER = f"""\
import sys
from oblique import cli
from oblique.core import catalog
from oblique.core.registry import discover_modules
catalog.module_specs = lambda: [spec for name, spec in discover_modules().items() if name in {FEW!r}]
sys.exit(cli.main(sys.argv[1:]))
"""
RUN_FOLDER = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


@pytest.fixture
def workdir(tmp_path, monkeypatch) -> Path:
    """A working directory inside ``tmp_path``, holding the reference patches the examples use."""
    folder = tmp_path / "work"
    folder.mkdir()
    for patch in (CHAIN, AUDIO):
        shutil.copy(patch, folder)
    own_patch(folder)
    monkeypatch.chdir(folder)
    return folder


def serve(workdir: Path, script, *, timeout: float = 120.0, flags: tuple[str, ...] = ()):
    """Start the server in *workdir*, run *script* with a client connected to it, and return its value."""
    server = StdioServerParameters(
        command=sys.executable,
        args=["-c", SERVER, "mcp", "--workdir", str(workdir), *flags],
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        cwd=ROOT,
    )

    async def run():
        async with Client(server, read_timeout_seconds=timeout) as client:
            return await script(client)

    return asyncio.run(run())


def local(arguments: dict) -> dict:
    """The arguments of an example, with its reference patches taken from the working directory."""
    inside = {key: Path(value).name if value in (CHAIN, AUDIO) else value for key, value in arguments.items()}
    if "options" in inside:
        inside["options"] = [option.replace(CHAIN, Path(CHAIN).name) for option in inside["options"]]
    return inside


def comparable(result: dict) -> dict:
    return steady(json.loads(RUN_FOLDER.sub("RUN", json.dumps(result))))


def pictures(result) -> list[Image.Image]:
    images = [block for block in result.content if block.type == "image"]
    decoded = [Image.open(io.BytesIO(base64.b64decode(block.data))) for block in images]
    for block, picture in zip(images, decoded):
        picture.load()
        assert block.mime_type == f"image/{picture.format.lower()}"
    return decoded


@pytest.mark.extended
def test_every_tool_returns_what_its_command_prints(require_gpu, workdir, monkeypatch):
    served = [spec for spec in all_tools() if spec.mcp]
    specs = [spec for spec in served if spec.cli]  # the rest, live_*, are in test_mcp_live.py
    examples = {spec.name: local(EXAMPLES[spec.name]) for spec in specs}

    async def script(client):
        listed = (await client.list_tools()).tools
        results = {spec.name: await client.call_tool(spec.name, examples[spec.name]) for spec in specs}
        return listed, results

    listed, results = serve(workdir, script)

    assert [(tool.name, tool.input_schema) for tool in listed] == [(spec.name, spec.params_schema) for spec in served]
    for tool, spec in zip(listed, served):
        assert tool.description.startswith(spec.summary)
        assert all(f"- {param.name}: {param.doc}" in tool.description for param in spec.params)

    shutil.rmtree(workdir / "projects")  # scaffold never overwrites
    few = [spec for name, spec in discover_modules().items() if name in FEW]
    monkeypatch.setattr(catalog, "module_specs", lambda: few)
    for spec in specs:
        result = results[spec.name]
        assert not result.is_error, f"{spec.name}: {result.content[0].text}"
        assert result.content[0].type == "text" and "\n" not in result.content[0].text
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            assert cli.main([*command_line(spec, examples[spec.name]), "--json"]) == 0
        assert comparable(result.structured_content) == comparable(json.loads(printed.getvalue())["result"]), spec.name

    for name, count in (
        ("contact_sheet", 2),
        ("render_frame", 1),
        ("compare", 1),
        ("critique", 3),
        ("describe_module", 1),
    ):
        assert len(pictures(results[name])) == count, name  # the sheet's second one is its burst
    assert pictures(results["render_frame"])[0].size == (64, 36)
    assert pictures(results["list_params"]) == []


def test_faults_are_results_and_edits_are_picked_up(require_gpu, workdir):
    patch = workdir / "patch.py"
    shader = workdir / "plain.frag"
    (workdir / "part.glsl").write_text("#define LEVEL 0.5\n")
    shader.write_text(SHADER)
    frame = {"patch": "patch.py", "warmup": 0.0, **SMALL}
    noisy = PATCH.replace("return {}", 'return print("noise on stdout") or {}')

    async def script(client):
        async def call(text: str, name: str = "render_frame", **arguments):
            patch.write_text(text)
            return await client.call_tool(name, arguments or frame)

        results = {
            "syntax": await call("def oblique_patch(:\n"),
            "exit": await call("raise SystemExit(3)\n"),
            "tick": await call(PATCH.replace("return {}", "return 1 / 0")),
            "good": await call(noisy),
        }
        shader.write_text(SHADER.replace("LEVEL", "nonsense"))
        results["shader"] = await call(noisy)
        shader.write_text(SHADER.replace("LEVEL", "1.0"))
        results["fixed"] = await call(noisy)
        results["outside"] = await call(noisy, patch=str(ROOT / "projects/umbra/patch.py"))
        results["type"] = await call(noisy, patch="patch.py", width="wide")
        results["unknown"] = await call(noisy, "nothing", patch="patch.py")
        return results

    results = serve(workdir, script)

    codes = {
        "syntax": "PATCH_IMPORT_FAILED",
        "exit": "PATCH_TICK_FAILED",
        "tick": "PATCH_TICK_FAILED",
        "shader": "SHADER_COMPILE",
        "outside": "USAGE_ERROR",
        "type": "USAGE_ERROR",
    }
    for name, code in codes.items():
        result = results[name]
        assert result.is_error and result.structured_content["code"] == code, name
        assert result.content[0].text.startswith(f"{code}: ")
    assert (results["tick"].structured_content["file"], results["tick"].structured_content["line"]) == (str(patch), 7)
    assert results["unknown"].is_error
    for name, red in (("good", 0.5), ("fixed", 1.0)):
        assert results[name].structured_content["metrics"]["mean_color_rgb"][0] == pytest.approx(red, abs=0.01)


def test_nothing_is_written_beside_a_module_outside_the_folder(workdir):
    async def script(client):
        note = {"patch": "projects.umbra.patch", "text": "colder"}
        return await client.call_tool("note", note), await client.call_tool("sketchbook", {"patch": note["patch"]})

    refused, read = serve(workdir, script)

    assert refused.is_error and refused.structured_content["code"] == "USAGE_ERROR"
    assert not read.is_error
    assert not (ROOT / "projects/umbra/sketchbook").exists()


def test_the_prompt_to_build_together(workdir):
    async def script(client):
        with_idea = await client.get_prompt("build_together", {"patch": "mine/patch.py", "idea": "cold and slow"})
        without = await client.get_prompt("build_together", {"patch": "mine/patch.py"})
        return [prompt.messages[0].content.text for prompt in (with_idea, without)]

    with_idea, without = serve(workdir, script)

    assert "mine/patch.py" in with_idea and "cold and slow" in with_idea and "in mind" not in without
    assert "oblique://building-together" in without


def test_resources(workdir):
    (workdir / "docs").mkdir()
    (workdir / "docs/agent-guide.md").write_text("# Guide\n")

    async def script(client):
        listed = (await client.list_resources()).resources
        texts = {str(r.uri): (await client.read_resource(str(r.uri))).contents[0].text for r in listed}
        return texts

    texts = serve(workdir, script)

    assert texts["oblique://guide"] == "# Guide\n"
    # The working directory has no catalogue, so it is the repository's.
    assert json.loads(texts["oblique://catalog"])["modules"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"patch": "../patch.py"},
        {"patch": "/elsewhere/patch.py:build"},
        {"a": "git:HEAD:../patch.py"},
        {"a": "take:1:../patch.py"},
        {"options": ["fine: level.contrast=2", "sly: take:1:/elsewhere/patch.py"]},
        {"options": ["sly: ../patch.py"]},
        {"b": "link/patch.py"},
        {"audio": "../track.wav"},
        {"out_dir": ".."},
        {"output": "/elsewhere/frame.png"},
        {"params": "link/look.json"},
        {"dest": "~"},
        {"compare": "../bench.json"},
        {"record": "../verdict.json"},
    ],
    ids=str,
)
def test_paths_outside_the_working_directory_are_refused(workdir, arguments):
    (workdir / "link").symlink_to(workdir.parent)

    with pytest.raises(ObliqueError) as caught:
        mcp_server.refuse_outside(arguments, workdir)
    assert caught.value.code == "USAGE_ERROR" and "outside the working directory" in caught.value.message


def test_paths_inside_and_names_are_accepted(workdir):
    accepted = {
        "patch": "projects.umbra.patch",
        "a": "git:HEAD~1:patch.py:build",
        "b": str(workdir / "patch.py"),
        "audio": "test:groove",
        "out_dir": "frames/../frames",
        "params": None,
    }

    mcp_server.refuse_outside(accepted, workdir)


def test_every_text_argument_is_known_to_be_a_path_or_not():
    paths = {*mcp_server._PATCH_ARGUMENTS, *mcp_server._PATH_ARGUMENTS, mcp_server._AUDIO_ARGUMENT}
    names = {
        "bursts",
        "category",
        "format",
        "key",
        "kind",
        "machine",
        "module_name",
        "name",
        "preset",
        "session",
        "size",
    }
    names |= {"module", "session", "scene", "scenes", "tag", "template", "keys", "note", "options", "question", "text"}
    text = {param.name for spec in all_tools() for param in spec.params if param.hint in (str, list[str])}

    assert not text - paths - names, "add a new path argument to mcp_server, or its name here"


def test_a_large_image_is_made_smaller_and_sent_as_jpeg(tmp_path):
    Image.frombytes("RGB", (2000, 1000), os.urandom(2000 * 1000 * 3)).save(tmp_path / "noise.png")
    Image.new("RGB", (100, 3000)).save(tmp_path / "tall.png")

    noise, tall = (mcp_server.encode_image(str(tmp_path / name)) for name in ("noise.png", "tall.png"))

    for block, kind, size in ((noise, "image/jpeg", (1568, 784)), (tall, "image/png", (52, 1568))):
        assert block.mime_type == kind
        assert Image.open(io.BytesIO(base64.b64decode(block.data))).size == size


def test_without_the_extra_the_command_says_how_to_install_it(monkeypatch, capsys):
    for name in ("mcp", "mcp.server"):
        monkeypatch.setitem(sys.modules, name, None)  # importing it raises ImportError

    assert cli.main(["mcp", "--json"]) == 10
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "MISSING_DEPENDENCY" and "pip install" in error["hint"] and "[mcp]" in error["hint"]


def test_a_git_reference_is_judged_by_its_spelling(workdir):
    """At the revision ``../side`` may have been a folder of its own, though it leads back inside now."""
    (workdir.parent / "side").symlink_to(workdir)
    mcp_server.refuse_outside({"a": "../side/patch.py"}, workdir)

    with pytest.raises(ObliqueError, match="outside the working directory"):
        mcp_server.refuse_outside({"a": "git:HEAD:../side/patch.py"}, workdir)


# -- What a call may take -------------------------------------------------------

ENDLESS = PATCH.replace("return {}", "\n        while True: pass")


@pytest.mark.parametrize(
    ("tool", "arguments", "reason"),
    [
        ("render_frame", {"width": 100_000}, "maximum"),
        ("render_frame", {"t": 1e12}, "maximum"),
        ("render_video", {"duration": 1e9}, "maximum"),
        ("render_video", {"fps": 100_000}, "maximum"),
        ("render_video", {"duration": 600, "width": 3840, "height": 2160}, "may draw"),
        ("render_video", {"duration": 60, "width": 1280, "height": 720, "metrics": True}, "in memory"),
        ("render_video", {"duration": 600, "width": 640, "height": 360, "format": "gif"}, "in memory"),
        ("contact_sheet", {"columns": 24, "rows": 24, "width": 1920, "height": 1080}, "in memory"),
        ("contact_sheet", {"width": 1920, "height": 1080, "bursts": ["1"] * 50}, "in memory"),
        ("check_patch", {"duration": 120, "width": 1920, "height": 1080}, "in memory"),
        ("bench", {"size": "9000x9000"}, "the most is"),
        ("bench", {"frames": 10**9}, "maximum"),
        ("render_frame", {"t": float("nan")}, "finite"),
        ("render_frame", {"set": {"a.b": float("inf")}}, "finite"),
    ],
)
def test_a_call_that_asks_for_too_much_is_refused(tool, arguments, reason):
    spec = next(spec for spec in all_tools() if spec.name == tool)

    with pytest.raises(ObliqueError, match=reason) as caught:
        mcp_server.read_arguments(spec, {"patch": "patch.py", **arguments})
    assert caught.value.code == "USAGE_ERROR"


def test_ordinary_calls_are_within_the_limits():
    specs = {spec.name: spec for spec in all_tools()}
    hd = {"width": 1920, "height": 1080}
    ordinary = [(name, example) for name, example in EXAMPLES.items()]
    ordinary += [
        ("render_frame", {"patch": "p", "width": 3840, "height": 2160}),
        ("render_video", {"patch": "p", "duration": 60, "fps": 60, **hd}),
        ("contact_sheet", {"patch": "p", "bursts": ["kicks"], **hd}),
        ("critique", {"patch": "p", **hd}),
        ("compare", {"a": "p", "b": "q", **hd}),
        ("check_patch", {"patch": "p", **hd}),
        ("profile", {"patch": "p"}),
        ("bench", {"suite": True}),
    ]
    for name, arguments in ordinary:
        mcp_server.read_arguments(specs[name], arguments)


@pytest.mark.extended
def test_a_patch_that_never_ends_costs_one_call(require_gpu, workdir):
    (workdir / "part.glsl").write_text("#define LEVEL 0.5\n")
    (workdir / "plain.frag").write_text(SHADER)
    frame = {"patch": "patch.py", "warmup": 0.0, **SMALL}

    async def script(client):
        async def call(text: str):
            (workdir / "patch.py").write_text(text)
            return await client.call_tool("render_frame", frame)

        ended = await call(ENDLESS)
        after = await call(PATCH)
        with contextlib.suppress(TimeoutError):  # the client takes the call back
            async with asyncio.timeout(1):
                (workdir / "patch.py").write_text(ENDLESS)
                await client.call_tool("render_frame", frame)
        began = asyncio.get_running_loop().time()
        again = await call(PATCH)
        return ended, after, again, asyncio.get_running_loop().time() - began

    ended, after, again, seconds = serve(workdir, script, flags=("--time-limit", "6"))

    assert ended.is_error and ended.structured_content["code"] == "TIME_LIMIT", ended.content[0].text
    for result in (after, again):
        assert not result.is_error, result.content[0].text
    assert seconds < 5  # it did not wait for the limit


def test_a_call_that_cannot_be_ended_is_given_up():
    done = threading.Event()

    async def script():
        worker = mcp_server.Worker(time_limit=0.2, grace=0.2)
        given_up = await worker.run(lambda limit: done.wait(20))
        refused = await worker.run(lambda limit: "not run")
        busy = worker.busy
        done.set()
        return given_up, refused, busy, await worker.run(lambda limit: "back")

    given_up, refused, busy, back = asyncio.run(script())

    for result in (given_up, refused):
        assert result.is_error and result.structured_content["code"] == "TIME_LIMIT"
        assert "Restart" in result.structured_content["hint"]
    assert busy and back == "back"
