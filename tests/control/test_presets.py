"""Presets: the files, the socket methods and morphs, ``--preset`` on the tools and on a show."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from oblique import cli
from oblique.control.actions import run_action
from oblique.control.features import presets as feature
from oblique.control.ramps import Ramps
from oblique.control.show import Show
from oblique.core import presets, renderer, sketchbook
from oblique.core.errors import ExitCode, ObliqueError
from oblique.core.param_store import ParamEntry, ParamStore
from oblique.testing.headless_show import HeadlessEngine
from oblique.toolkit.session import open_renderer
from tests.conftest import create_gpu_context
from tests.control.test_control_server import CHAIN, FPS, Stage, open_stage  # noqa: F401

A, B = "level.contrast", "composite.mix"


@pytest.fixture(autouse=True)
def own_shaders():
    """Compiled shaders are cached across GL contexts, and these tests use several."""
    renderer.cleanup_shader_cache()
    yield
    renderer.cleanup_shader_cache()


@pytest.fixture
def chain(tmp_path) -> str:
    """A copy of the chain patch, so that its presets go to a temporary folder."""
    return str(shutil.copy(CHAIN, tmp_path / "chain.py"))


@pytest.fixture
def show_stage(open_stage, chain):  # noqa: F811
    stage: Stage = open_stage(chain)
    feature.install(SimpleNamespace(loaded=stage.loaded, server=stage.server, store=stage.store))
    return stage


def write(chain: str, name: str, values: dict, **more) -> Path:
    path = presets.preset_path(chain, name)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"version": 1, "values": values, **more}))
    return path


def test_save_then_load_restores_every_value_exactly(show_stage) -> None:
    client = show_stage.connect()
    show_stage.call(client, "params.set", key=A, value=1.7000000000000002)
    before = {entry.key: entry.value for entry in show_stage.store.all_entries()}

    saved = show_stage.call(client, "preset.save", name="warm night", slot=3)
    for entry in list(show_stage.store.all_entries()):
        show_stage.store.set(entry.key, entry.min)
    loaded = show_stage.call(client, "preset.load", name="warm night")

    assert loaded == {"name": "warm night", "unknown": []}
    assert {entry.key: entry.value for entry in show_stage.store.all_entries()} == before
    data = json.loads(Path(saved["path"]).read_text())
    assert data["version"] == 1 and data["patch"] == "chain.py" and data["slot"] == 3 and data["created"]
    assert data["values"] == before and A not in data["untouched"] and B in data["untouched"]


def test_the_output_level_is_not_part_of_a_preset(show_stage) -> None:
    show_stage.store.register("level", group="master", default=1.0)
    saved = show_stage.call(show_stage.connect(), "preset.save", name="look")
    assert "master.level" not in json.loads(Path(saved["path"]).read_text())["values"]


def test_a_load_leaves_alone_what_nothing_had_set(show_stage) -> None:
    client = show_stage.connect()
    show_stage.store.set(A, 2.0)
    show_stage.call(client, "preset.save", name="one")
    show_stage.call(client, "preset.load", name="one")
    assert show_stage.store.entry(A).overridden and not show_stage.store.entry(B).overridden


def test_a_load_tells_the_client_that_asked(show_stage, chain) -> None:
    write(chain, "one", {A: 2.0})
    client = show_stage.connect("param_changed")
    show_stage.call(client, "preset.load", name="one")
    assert show_stage.event(client, "param_changed") == {"values": {A: 2.0}}


def test_a_morph_is_at_the_midpoint_halfway_and_a_new_load_starts_there(show_stage, chain) -> None:
    write(chain, "up", {A: 2.3})
    write(chain, "down", {A: 0.3})
    client = show_stage.connect()
    start = show_stage.store.get(A)  # 1.3, the patch's own
    show_stage.frame()

    def frames(seconds: float) -> None:
        for _ in range(round(seconds * FPS)):
            show_stage.frame()

    show_stage.call(client, "preset.load", name="up", morph_s=2)
    frames(1.0)
    middle = show_stage.store.get(A)
    assert middle == pytest.approx((start + 2.3) / 2, abs=0.03)

    show_stage.call(client, "preset.load", name="down", morph_s=2)
    assert show_stage.store.get(A) == pytest.approx(middle, abs=0.03)
    frames(1.0)
    assert show_stage.store.get(A) == pytest.approx((middle + 0.3) / 2, abs=0.04)
    frames(1.1)
    assert show_stage.store.get(A) == 0.3


def test_whole_numbers_and_switches_change_halfway(tmp_path) -> None:
    store = ParamStore()
    for key, kind, top in (("m.count", "int", 10.0), ("m.on", "bool", 1.0), ("m.level", "float", 10.0)):
        store._entries[key] = ParamEntry(key, "m", key[2:], 0.0, 0.0, top, kind)
    patch_file = tmp_path / "patch.py"
    write(str(patch_file), "full", {"m.count": 10, "m.on": 1, "m.level": 10})
    ramps = Ramps(store)

    presets.load_preset(patch_file, "full", store, ramps=ramps, morph_s=2.0)
    ramps.advance(0.99)
    assert (store.get("m.count"), store.get("m.on")) == (0.0, 0.0)
    ramps.advance(0.01)
    assert (store.get("m.count"), store.get("m.on"), store.get("m.level")) == (10.0, 1.0, 5.0)


def test_an_unknown_key_is_reported_and_the_rest_loads(show_stage, chain) -> None:
    write(chain, "old", {A: 2.0, "gone.value": 1.0})
    client = show_stage.connect()
    assert show_stage.call(client, "preset.load", name="old")["unknown"] == ["gone.value"]
    assert show_stage.store.get(A) == 2.0


def test_list_slots_and_the_action(show_stage, chain) -> None:
    client = show_stage.connect()
    write(chain, "of-another", {A: 1.0}, patch="other.py")
    write(chain, "broken", {A: "high"})
    show_stage.call(client, "preset.save", name="a", slot=1)
    show_stage.call(client, "preset.save", name="b")
    show_stage.call(client, "preset.save", name="c", slot=1)  # takes it from a
    show_stage.call(client, "preset.save", name="b", slot=2)
    show_stage.call(client, "preset.save", name="b")  # keeps it

    listed = show_stage.call(client, "preset.list")
    assert [(item["name"], item["slot"]) for item in listed] == [("c", 1), ("b", 2), ("a", None)]

    write(chain, "one", {A: 2.0})
    assert run_action("preset.load", name="one") == {"name": "one", "unknown": []}
    assert show_stage.store.get(A) == 2.0


@pytest.mark.parametrize(
    ("method", "params", "code"),
    [
        ("preset.load", {"name": "nothing"}, "PRESET_NOT_FOUND"),
        ("preset.load", {"name": "../chain"}, "PRESET_INVALID"),
        ("preset.save", {"name": ".hidden"}, "PRESET_INVALID"),
        ("preset.save", {"name": "x", "slot": 10}, "PRESET_INVALID"),
        ("preset.save", {"name": "of-another"}, "PRESET_INVALID"),
        ("preset.load", {"name": "broken"}, "PRESET_INVALID"),
        ("preset.load", {"name": "of-another", "morph_s": -1}, "USAGE_ERROR"),
    ],
)
def test_what_is_refused(show_stage, chain, method, params, code) -> None:
    write(chain, "of-another", {A: 1.0}, patch="other.py")
    write(chain, "broken", {A: 1.0}, slot=12)
    assert show_stage.refused(show_stage.connect(), method, **params) == code


def test_render_with_a_preset_writes_the_bytes_of_set(chain, tmp_path, capsys) -> None:
    create_gpu_context().release()
    write(chain, "look", {A: 2.0, B: 0.25, "gone.value": 1.0})
    common = ["render", chain, "--t", "1", "--width", "64", "--height", "36", "--json"]

    def render(name: str, *options: str) -> tuple[bytes, list]:
        out = tmp_path / f"{name}.png"
        assert cli.main([*common, "--output", str(out), *options]) == 0
        return out.read_bytes(), json.loads(capsys.readouterr().out)["warnings"]

    by_set, _ = render("set", "--set", f"{A}=2", "--set", f"{B}=0.25")
    by_preset, warnings = render("preset", "--preset", "look")
    plain, _ = render("plain")
    assert by_preset == by_set != plain
    assert warnings[0]["details"] == {"unknown": ["gone.value"]}

    over, _ = render("over", "--preset", "look", "--set", f"{B}=0.9")
    assert over == render("set-over", "--set", f"{A}=2", "--set", f"{B}=0.9")[0] != by_preset


@pytest.mark.extended
def test_sheet_and_check_take_a_preset(chain, tmp_path, capsys) -> None:
    create_gpu_context().release()
    write(chain, "look", {A: 2.0, "gone.value": 1.0})
    size = ["--width", "64", "--height", "36", "--json"]

    sheet = ["sheet", chain, "--preset", "look", "--duration", "0.2", "--out-dir", str(tmp_path / "s")]
    assert cli.main([*sheet, *size]) == 0
    capsys.readouterr()

    check = ["check", chain, "--preset", "look", "--duration", "0.2", "--fps", "10"]
    cli.main([*check, *size])
    findings = json.loads(capsys.readouterr().out)["result"]["findings"]
    assert any("gone.value" in finding["message"] for finding in findings)

    assert cli.main(["check", chain, "--preset", "nothing", *size]) == ExitCode.USAGE
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "PRESET_NOT_FOUND"


def test_a_show_starts_with_a_preset_and_values_over_it(chain) -> None:
    create_gpu_context().release()
    write(chain, "look", {A: 2.0, B: 0.25})
    with Show(chain, control=False) as show:
        loaded = show.load((32, 18), {B: 0.9}, "look")
        assert (show.store.get(A), show.store.get(B)) == (2.0, 0.9)
        seen = []
        show.on_frame(lambda dt: seen.extend(show.server.call("preset.list")) or show.quit())
        show.run(HeadlessEngine(loaded.patch, 32, 18, paced=False), sound=False)
    assert [item["name"] for item in seen] == ["look"]


def test_live_takes_a_preset(chain, capsys) -> None:
    assert cli.main(["live", chain, "--preset", "look", "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["preset"] == "look"


def test_a_preset_that_is_not_there(chain) -> None:
    with pytest.raises(ObliqueError) as caught:
        presets.read_preset(chain, "nothing")
    assert caught.value.code == "PRESET_NOT_FOUND" and caught.value.exit_code == ExitCode.USAGE


def test_a_value_past_its_range_comes_back_with_a_preset_and_a_take(show_stage, chain, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client, store = show_stage.connect(), show_stage.store
    high = store.entry(A).max
    assert show_stage.call(client, "params.widen", key=A, to=high + 2) == {"key": A, "min": 0.0, "max": high + 2}
    show_stage.call(client, "params.set", key=A, value=high + 1)
    show_stage.call(client, "preset.save", name="far")
    file = Path(chain)
    sketchbook.save_take(file, sketchbook.own_files(file, []), sketchbook.set_values(store))
    show_stage.call(client, "params.reset", keys=[A])
    assert (store.get(A), store.entry(A).max) != (high + 1, high + 2) and store.entry(A).max == high

    show_stage.call(client, "preset.load", name="far")
    assert store.get(A) == high + 1
    with sketchbook.opened(f"take:1:{chain}") as (ref, values):
        with open_renderer(ref, width=32, height=18, set=values) as renderer_:
            assert renderer_.runner.store.get(A) == high + 1
