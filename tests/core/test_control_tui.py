"""The terminal panel, with Textual's test pilot, against headless shows in processes of their own."""

from __future__ import annotations

import ast
import asyncio
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from textual.widgets import Footer, Input

from oblique import cli
from oblique.control import sessions
from oblique.control.client import ControlClient
from oblique.core import control_tui
from oblique.core.control_tui import ControlTUI, PanelState, status_line
from oblique.core.control_tui_widgets import ChartRow, GroupHeader, LogBuffer, LogPanel, ParamBar, widget_id

ROOT = Path(__file__).resolve().parents[2]
SPEED = "my group.spe ed ü π [red]"
DOTTED = "feedback.direction.x"
PATCH = f"""from oblique import ObliquePatch
from oblique.core.live_api import chart, slider
from oblique.core.logger import info
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams

def oblique_patch(width, height):
    store = slider("spe ed ü π [red]", max=4.0, default=1.0, group="my group")
    slider("direction.x", min=-1.0, max=1.0, default=0.0, group="feedback")
    slider("flood", max=1.0, default=0.0, group="test")
    cube = RotatingCube(RotatingCubeParams(width=width, height=height, speed=store.bind({SPEED!r})))
    flooded = []
    def tick(t):
        chart("a chart [x]", t)
        if store.get("test.flood") and not flooded:
            flooded.append(True)
            for number in range(5000):
                info(f"line {{number}} [/bold]")
            info("the flood is over")
        return cube
    return ObliquePatch(tick_callback=tick)
"""


def entry(key: str, **changes) -> dict:
    """One item of ``params.list``."""
    group = key.rpartition(".")[0]
    info = {"key": key, "group": group, "value": 0.5, "min": 0.0, "max": 1.0, "step": None}
    return {**info, "kind": "float", "bound": False, "shown": True, **changes}


@pytest.fixture
def start_show(tmp_path) -> Iterator[Callable[[], subprocess.Popen]]:
    (tmp_path / "patch.py").write_text(PATCH, encoding="utf-8")
    command = [sys.executable, "-m", "oblique.testing.headless_show", str(tmp_path / "patch.py")]
    command += ["--size", "64x36", "--seconds", "120"]
    processes: list[subprocess.Popen] = []

    def start() -> subprocess.Popen:
        processes.append(subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL))
        sessions.wait_for_session(processes[-1])
        return processes[-1]

    yield start
    for process in processes:
        process.kill()
        process.wait()


def drive(test: Callable, app: ControlTUI) -> None:
    async def run() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await test(pilot)

    asyncio.run(run())


async def until(pilot, done: Callable[[], object], seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, "nothing came"
        # Not pilot.pause(), which waits for an idle process: on a loaded machine a state can pass by then.
        await asyncio.sleep(0.02)


def panel(**options) -> ControlTUI:
    return ControlTUI(log_file=None, **options)


def value_in_show(pid: int, key: str) -> float:
    with ControlClient.connect(pid, role="artist") as show:
        return next(item["value"] for item in show.call("params.list") if item["key"] == key)


def bar(app: ControlTUI, key: str) -> ParamBar:
    return app.query_one(f"#{widget_id(key)}", ParamBar)


def logged(app: ControlTUI) -> str:
    return "\n".join(f"{line.level} {line.message}" for line in app.logs.shown)


def test_any_key_renders_and_can_be_changed(start_show) -> None:
    pid = start_show().pid
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: len(app.query(ParamBar)) == 4 and app.state.telemetry and app.focused_key)
        assert [header.group for header in app.query(GroupHeader)] == ["my group", "feedback", "test", "master"]
        assert app.focused_key == SPEED  # not master.level, though it is listed first
        assert SPEED in str(bar(app, SPEED).render())
        for key, expected in ((SPEED, 1.04), (DOTTED, 0.02)):
            bar(app, key).focus()
            await until(pilot, lambda key=key: app.focused_key == key)
            await pilot.press("right")
            await until(pilot, lambda key=key: app.focused_key == key)
            await until(pilot, lambda key=key, expected=expected: value_in_show(pid, key) == pytest.approx(expected))

        # A drag on the bar, and a value set by someone else.
        await pilot.click(f"#{widget_id(DOTTED)}", offset=(bar(app, DOTTED).size.width - 17, 0))
        await until(pilot, lambda: value_in_show(pid, DOTTED) > 0.9)
        with ControlClient.connect(pid, role="artist") as other:
            other.call("params.set", key=SPEED, value=3.0)
        await until(pilot, lambda: bar(app, SPEED).value == 3.0)

        await until(pilot, lambda: app.query(ChartRow) and "audio" in str(status_line(app.state)))
        # Status, log and keys each have rows of their own.
        rows = [app.query_one(part).region for part in ("#sliders", "#log", "#status", Footer)]
        assert all(upper.bottom <= lower.y for upper, lower in zip(rows, rows[1:]))
        assert rows[0].height > 5 and rows[2].height >= 1 and rows[3].bottom == pilot.app.size.height
        line = str(status_line(app.state))
        dropped = f"dropped {app.state.telemetry['dropped']}"  # 0 unless the machine is busy
        assert all(part in line for part in ("connected", "fps", "p99", dropped, "audio none"))
        await pilot.press("r")
        await until(pilot, lambda: "reload ok" in str(status_line(app.state)))
        assert "chart" not in logged(app)

    drive(test, app)


def test_filter(start_show) -> None:
    start_show()
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: len(app.query(ParamBar)) == 4)
        await pilot.press("slash", "d", "i", "r", "enter")
        assert [widget.key for widget in app.query(ParamBar) if widget.display] == [DOTTED]
        assert [header.group for header in app.query(GroupHeader) if header.display] == ["feedback"]
        assert app.focused_key == DOTTED
        await pilot.press("escape")
        assert all(widget.display for widget in app.query(ParamBar))
        assert not app.query_one(Input).display

    drive(test, app)


def test_s_saves_a_preset_and_shift_digits_load_slots(start_show, tmp_path) -> None:
    pid = start_show().pid
    app = panel()

    def show_call(method: str, **params):
        with ControlClient.connect(pid, role="artist") as show:
            return show.call(method, **params)

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected and len(app.query(ParamBar)) == 4)
        bar(app, SPEED).focus()

        # "s" asks; keys typed there are text, not commands, and escape saves nothing.
        await pilot.press("s", "q", "escape")
        await pilot.pause(0.2)
        assert show_call("preset.list") == [] and app.focused_key == SPEED and app.state.connected
        show_call("params.set", key=SPEED, value=3.0)
        await pilot.press("s", "s", "l", "o", "w", "enter")
        await until(pilot, lambda: "Saved preset 'slow'" in logged(app))
        assert [item["name"] for item in show_call("preset.list")] == ["slow"]
        assert app.focused_key == SPEED

        show_call("preset.save", name="slow", slot=1)
        show_call("params.set", key=SPEED, value=2.0)
        show_call("preset.save", name="two", slot=2)
        show_call("preset.save", name="nine", slot=9)
        for key, slot, name, value in (("exclamation_mark", 1, "slow", 3.0), ("at", 2, "two", 2.0)):
            await pilot.press(key)
            await until(pilot, lambda: f"Loaded preset '{name}' (slot {slot})" in logged(app))  # noqa: B023
            await until(pilot, lambda: bar(app, SPEED).value == value)  # noqa: B023
            assert value_in_show(pid, SPEED) == value
        await pilot.press("left_parenthesis")
        await until(pilot, lambda: "Loaded preset 'nine' (slot 9)" in logged(app))
        await pilot.press("number_sign")
        await until(pilot, lambda: "No preset is in slot 3" in logged(app))

    drive(test, app)
    assert (tmp_path / "presets" / "slow.json").is_file()


def test_disconnects_and_reconnects_to_a_new_show(start_show) -> None:
    first = start_show()
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected and app.query(ParamBar))
        first.send_signal(signal.SIGKILL)
        first.wait()
        await until(pilot, lambda: not app.state.connected)
        assert str(status_line(app.state)).startswith("disconnected")
        second = start_show()  # returns once the new show accepts connections
        await until(pilot, lambda: app.state.connected, seconds=2.0)
        await until(pilot, lambda: app.sub_title.endswith(f"(pid {second.pid})"))
        bar(app, SPEED).focus()
        await pilot.press("right")
        await until(pilot, lambda: value_in_show(second.pid, SPEED) == pytest.approx(1.04))

    drive(test, app)


def test_a_single_q_does_not_quit_and_two_end_the_show(start_show, monkeypatch) -> None:
    process = start_show()
    app = panel()
    now = [100.0]
    clock = SimpleNamespace(monotonic=lambda: now[0])

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected)
        monkeypatch.setattr(control_tui, "time", clock)
        await pilot.press("q")
        now[0] += 1.1  # too late to count as the second
        await pilot.press("q")
        await pilot.pause(0.3)
        assert app.is_running and process.poll() is None
        now[0] += 0.9
        await pilot.press("q")
        monkeypatch.setattr(control_tui, "time", time)
        await until(pilot, lambda: process.poll() is not None)

    drive(test, app)
    assert process.returncode == 0


def test_blackout_freeze_and_panic_keys(start_show) -> None:
    pid = start_show().pid
    app = panel()

    def shows(*words: str) -> bool:
        line = str(status_line(app.state))
        return all((word in line) is (word in words) for word in ("BLACKOUT", "FROZEN"))

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected and app.query(ParamBar) and "frozen" in app.state.status)
        assert shows()
        for key, words in (("b", ["BLACKOUT"]), ("f", ["BLACKOUT", "FROZEN"]), ("b", ["FROZEN"]), ("f", [])):
            await pilot.press(key)
            await until(pilot, lambda words=words: shows(*words))

        await pilot.press("f")
        await until(pilot, lambda: shows("FROZEN"))
        await pilot.press("slash", "b", "f")  # typed into the filter, not commands
        await pilot.pause(0.3)
        assert app.query_one(Input).value == "bf" and shows("FROZEN")
        await pilot.press("ctrl+p")  # panic works from there too
        await until(pilot, lambda: shows("BLACKOUT"))
        with ControlClient.connect(pid, role="artist") as other:
            other.call("blackout", on=False)
        await until(pilot, lambda: shows())

    drive(test, app)


def test_keys_for_building_together(start_show, tmp_path) -> None:
    pid = start_show().pid
    app = panel()

    def line() -> str:
        return str(status_line(app.state))

    async def test(pilot) -> None:
        await until(pilot, lambda: app.query(ParamBar) and "take" in app.state.status)
        with ControlClient.connect(pid, role="artist") as agent:
            agent.call("options.offer", question="Which?", options=[{"name": "fast [x]", "values": {SPEED: 3.0}}])
            await until(pilot, lambda: "Which?" in line() and "fast [x]" in line())
            await pilot.press("o")
            await until(pilot, lambda: app.state.status["options"]["showing"] == "fast [x]")
            await pilot.press("k")
            await until(pilot, lambda: app.state.status["options"] is None)
            assert value_in_show(pid, SPEED) == 3.0

            await pilot.press("n", "o", "k", "enter")  # typed there they are words
            await until(pilot, lambda: "Noted" in logged(app))
            await pilot.press("t")
            await until(pilot, lambda: "Kept take 1" in logged(app) and "take 1" in line())
            agent.call("params.set", key=SPEED, value=1.0)
            await until(pilot, lambda: "take 1 + changes" in line())
            await pilot.press("left_square_bracket")
            await until(pilot, lambda: "Take 1: no note; what was on screen is take 2" in logged(app))
            assert value_in_show(pid, SPEED) == 3.0

            shown = len(app.query(ParamBar))
            await pilot.press("a")
            await until(pilot, lambda: len(app.query(ParamBar)) > shown)
            bar(app, "rotating_cube.speed")
            await pilot.press("a")
            await until(pilot, lambda: len(app.query(ParamBar)) == shown)

            await pilot.press("comma")
            start = app.state.telemetry["t"]
            await until(pilot, lambda: app.state.telemetry["t"] > start + 0.8)
            await pilot.press("full_stop")
            await until(pilot, lambda: "loop " in line())
            await pilot.press("c")
            await until(pilot, lambda: "loop " not in line())

            agent.call("note.add", text="look [here]", by="agent")
            await until(pilot, lambda: "Agent, note: look [here]" in logged(app))
            kinds = [entry["kind"] for entry in agent.call("journal.list")]
            assert kinds == ["kept", "note", "take", "take", "restored", "note"]

    drive(test, app)


def test_a_flood_of_log_lines_leaves_the_panel_responsive(start_show) -> None:
    pid = start_show().pid
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected and app.query(ParamBar))
        began = time.monotonic()
        before = len(app.logs.shown)
        app.send("params.set", key="test.flood", value=1.0)
        await until(pilot, lambda: "log messages not shown" in logged(app))
        bar(app, SPEED).focus()
        pressed = time.monotonic()
        await pilot.press("right")
        await until(pilot, lambda: value_in_show(pid, SPEED) == pytest.approx(1.04))
        assert time.monotonic() - pressed < 1.0
        await until(pilot, lambda: "the flood is over" in logged(app))
        assert len(app.logs.shown) - before <= 20 * (time.monotonic() - began + 1)

    drive(test, app)


@pytest.mark.extended
def test_two_hundred_values_build_in_under_200_ms() -> None:
    app = panel(session=1)  # no show
    entries = [entry(f"module_{number // 10}.field_{number}") for number in range(200)]

    async def test(pilot) -> None:
        took = []
        for _ in range(3):  # the best of three, as other work on the machine is not the panel's
            await app.show_params([])
            began = time.perf_counter()
            await app.show_params(entries)
            took.append(time.perf_counter() - began)
        assert len(app.query(ParamBar)) == 200 and len(app.query(GroupHeader)) == 20
        assert min(took) < 0.2, [f"{seconds * 1000:.0f} ms" for seconds in took]

    drive(test, app)


def test_only_what_is_shown_has_a_slider_and_odd_values_do_not_break_it() -> None:
    app = panel(session=1)

    async def test(pilot) -> None:
        odd = entry("a.nan", value=None, min=None, max=None, kind="int", bound=True)
        await app.show_params([odd, entry("a.hidden", shown=False), entry("a." + "long name " * 20)])
        await pilot.pause()
        assert [widget.key.split(".")[1][:3] for widget in app.query(ParamBar)] == ["nan", "lon"]
        assert "a.nan \u00d7" in str(bar(app, "a.nan").render())
        await app.show_params([entry("a.nan", value="text")])
        assert bar(app, "a.nan").value == 0.0
        await pilot.press("right", "q")
        assert app.is_running
        await pilot.press("q")  # without a show, the second q leaves
        await until(pilot, lambda: not app.is_running, seconds=5.0)

    drive(test, app)


def test_a_failed_call_is_the_last_error(start_show) -> None:
    start_show()
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: app.state.connected)
        app.send("params.set", key="nope", value=1.0)
        await until(pilot, lambda: "last error PARAM_UNKNOWN" in str(status_line(app.state)))
        assert "PARAM_UNKNOWN" in logged(app)

    drive(test, app)


def test_the_status_names_the_file_and_line_of_an_error() -> None:
    app = panel(session=1)
    app.state.error = {"code": "PATCH_ERROR", "file": "/some/where/patch.py", "line": 12}

    assert "last error PATCH_ERROR patch.py:12" in str(status_line(app.state))


def test_the_panel_of_live_leaves_when_its_show_process_is_gone() -> None:
    app = panel(session=1, owner=1)  # not the parent of this process

    async def run() -> None:
        async with app.run_test() as pilot:
            await until(pilot, lambda: not app.is_running, seconds=5.0)

    asyncio.run(run())


def test_the_log_collapses_repeats_and_shows_20_lines_a_second() -> None:
    logs = LogBuffer()
    for _ in range(50):
        logs.add("INFO", "again")
    logs.take(0.0)
    assert [(line.message, line.count) for line in logs.shown] == [("again", 50)]
    logs.add("INFO", "again")
    assert logs.take(0.1) and logs.shown[-1].count == 51

    for number in range(5000):
        logs.add("INFO", f"line {number}")
    logs.take(0.5)
    assert len(logs.shown) == 20  # "again", the count of those left out, and 18 lines
    assert logs.shown[1].message == "4900 log messages not shown"
    assert not logs.take(0.9)
    logs.take(1.1)
    assert len(logs.shown) == 21 and logs.shown[-1].message == "line 4918"
    assert len(logs.unsaved()) == 5051 and not logs.unsaved()


def test_the_log_panel_takes_text_that_looks_like_markup() -> None:
    app = panel(session=1)

    async def test(pilot) -> None:
        app.logs.add("ERROR", "[/bold] [not a tag")
        await until(pilot, lambda: app.query_one(LogPanel).lines)

    drive(test, app)


def test_a_list_key_logs_the_command() -> None:
    app = panel(session=1)

    async def test(pilot) -> None:
        await pilot.press("l")
        await until(pilot, lambda: "RotatingCube" in logged(app), seconds=30.0)  # the panel drains unsaved()

    drive(test, app)


def test_oblique_panel_takes_a_running_session(capsys) -> None:
    assert cli.build_parser().parse_args(["panel"]).session == "latest"
    assert cli.main(["panel", "--session", "1", "--json"]) != 0
    assert "SESSION_NOT_FOUND" in capsys.readouterr().out


def test_no_pickle_and_no_multiprocessing_connection() -> None:
    files = [*(ROOT / "oblique/control").rglob("*.py"), *(ROOT / "oblique/core").glob("control_*.py")]
    files.append(ROOT / "oblique/live.py")
    assert len(files) > 12
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}" for alias in node.names]
            for name in names:
                assert name.split(".")[0] not in ("pickle", "multiprocessing"), f"{path.name}: {name}"


def test_shift_m_starts_midi_learn_for_the_focused_slider() -> None:
    app = panel()
    calls: list[tuple[str, dict]] = []
    app.send = lambda method, on_result=None, **params: calls.append((method, params))

    async def test(pilot) -> None:
        await pilot.press("M")
        await app.show_params([entry("test.level"), entry("test.other")])
        await pilot.pause()
        bar(app, "test.other").focus()
        await pilot.press("M")
        assert calls == [("midi.learn", {"key": "test.other"})]
        await until(pilot, lambda: "focus a slider first" in logged(app))

    drive(test, app)


def test_the_status_shows_what_midi_learn_does() -> None:
    state = PanelState(connected=True)

    def line(**midi) -> str:
        state.status["midi"] = {"devices": ["Knobs"], "learning": None, "outcome": None, **midi}
        return status_line(state).plain

    assert "MIDI" not in line()
    assert "MIDI learn a[0]: move a control" in line(learning={"key": "a[0]"})
    assert "no MIDI input" in line(learning={"key": "a"}, devices=[])
    learned = {"result": "learned", "mapping": {"cc": 7, "key": "a.b"}}
    assert "MIDI CC 7 \u2192 a.b" in line(outcome=learned)
    assert "MIDI note 36 \u2192 blackout" in line(outcome={**learned, "mapping": {"note": 36, "action": "blackout"}})
    assert "MIDI learn a.b timed out" in line(outcome={"result": "timeout", "key": "a.b"})


def test_learning_from_the_panel_reaches_the_show(start_show) -> None:
    pid = start_show().pid
    app = panel()

    async def test(pilot) -> None:
        await until(pilot, lambda: len(app.query(ParamBar)) == 4 and app.focused_key)  # the panel's own focus first
        bar(app, DOTTED).focus()
        await until(pilot, lambda: app.focused_key == DOTTED)
        await pilot.press("M")
        await until(pilot, lambda: f"MIDI learn {DOTTED}: move a control" in status_line(app.state).plain)
        with ControlClient.connect(pid, role="artist") as show:
            assert show.call("midi.list")["learning"] == {"key": DOTTED}

    drive(test, app)


def test_the_status_line_shows_the_gear_that_is_followed() -> None:
    from types import SimpleNamespace

    from oblique.core.control_tui import _gear

    def line(**gear) -> str | None:
        shown = _gear(SimpleNamespace(status={"gear": gear or None}))
        return None if shown is None else shown.plain

    playing = {"device": "Tonverk", "bpm": 126.0, "playing": True, "synced": True, "pattern": "A02"}
    assert line() is None
    assert line(**playing) == "Tonverk 126.0 BPM A02"
    assert line(**{**playing, "synced": False}) == "Tonverk 126.0 BPM A02, clock lost"
    assert line(**{**playing, "playing": False, "synced": False}) == "Tonverk 126.0 BPM stopped A02"
    assert line(device=None, bpm=None, playing=False, synced=False, pattern="B01") == "pattern B01"
