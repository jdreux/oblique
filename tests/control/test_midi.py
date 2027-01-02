"""MIDI mappings, pickup, slew, learn and ``midi.json``, with fake ports in place of controllers."""

from __future__ import annotations

import json
from pathlib import Path

import mido
import pytest

from oblique import cli
from oblique.control import actions
from oblique.control.show import Show
from oblique.core import logger
from oblique.core.errors import ObliqueError
from oblique.core.midi_mapper import MidiMapper
from oblique.core.param_store import ParamStore
from oblique.inputs.midi.core.midi_ports import MidiPorts
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context


class Port:
    def __init__(self, name: str) -> None:
        self.name, self.closed, self.queue, self.broken = name, False, [], False

    def iter_pending(self):
        if self.broken:
            raise OSError("unplugged")
        taken, self.queue = self.queue, []
        return iter(taken)

    def close(self) -> None:
        self.closed = True


class Backend:
    """Stands in for :mod:`mido`."""

    def __init__(self, *names: str) -> None:
        self.names = list(names)
        self.ports: dict[str, Port] = {}

    def get_input_names(self) -> list[str]:
        return list(self.names)

    def open_input(self, name: str) -> Port:
        self.ports[name] = Port(name)
        return self.ports[name]

    def cc(self, value: int, number: int = 7, name: str = "Knobs", channel: int = 0) -> None:
        self.ports[name].queue.append(mido.Message("control_change", control=number, value=value, channel=channel))

    def note(self, velocity: int, number: int = 36, name: str = "Knobs") -> None:
        self.ports[name].queue.append(mido.Message("note_on", note=number, velocity=velocity))


class Rig:
    def __init__(self, *names: str, path: Path | None = None) -> None:
        self.time = 0.0
        self.store = ParamStore()
        for name, default in (("a", 5.0), ("b", 0.0)):
            self.store.register(name, group="p", default=default, min=0.0, max=10.0)
        self.backend = Backend(*(names or ("Knobs",)))
        self.ports = MidiPorts("all", self.backend)
        self.ports.open()
        self.mapper = MidiMapper(self.store, now=lambda: self.time)
        self.mapper.set_input(self.ports)
        if path is not None:
            self.mapper.load(path)

    def turn(self, value: int, **message) -> float:
        self.backend.cc(value, **message)
        self.mapper.poll()
        return self.store.get("p.a")


@pytest.fixture(autouse=True)
def no_actions(monkeypatch):
    monkeypatch.setattr(actions, "_actions", {})


def test_a_control_change_scales_into_the_range() -> None:
    rig = Rig()
    rig.mapper.learn("p.a", pickup=False)
    assert rig.turn(127) == 10.0
    assert rig.turn(0) == 0.0
    assert rig.turn(64) == pytest.approx(10 * 64 / 127)
    rig.mapper.learn("p.a", min=8.0, max=2.0, pickup=False)  # turned round
    assert rig.turn(127) == 2.0


def test_pickup_holds_the_value_until_the_knob_crosses_it() -> None:
    rig = Rig()
    rig.mapper.map(7, "p.a")
    assert rig.turn(0) == 5.0
    assert rig.turn(40) == 5.0
    assert rig.turn(90) == pytest.approx(10 * 90 / 127)  # passed 5
    assert rig.turn(10) == pytest.approx(10 * 10 / 127)

    rig.store.set("p.a", 9.0)  # by a slider: the knob lets go
    assert rig.turn(20) == 9.0
    assert rig.turn(127) == 10.0


def test_pickup_at_the_value_and_at_the_end_of_a_narrow_range() -> None:
    rig = Rig()
    rig.mapper.map(7, "p.a")
    assert rig.turn(64) == pytest.approx(10 * 64 / 127)  # within a step of 5
    rig.mapper.learn("p.a", min=0.0, max=2.0)  # 5 is out of its reach
    assert rig.turn(60) == pytest.approx(10 * 64 / 127)
    assert rig.turn(127) == 2.0


def test_values_slew_over_30_ms() -> None:
    rig = Rig()
    rig.mapper.learn("p.a", pickup=False)
    rig.backend.cc(127)
    seen = []
    for _ in range(3):
        rig.mapper.poll(0.01)
        seen.append(rig.store.get("p.a"))
    assert seen == [pytest.approx(5 + 5 / 3), pytest.approx(5 + 10 / 3), 10.0]

    rig.backend.cc(0)
    rig.mapper.poll(0.01)
    rig.store.set("p.a", 3.0)  # ends the slew
    rig.mapper.poll(0.05)
    assert rig.store.get("p.a") == 3.0


def test_learn_binds_the_next_control_moved() -> None:
    rig = Rig()
    rig.mapper.learn("p.a")
    assert rig.mapper.learning == {"key": "p.a"}
    rig.backend.note(100)  # a value takes a controller, not a key
    rig.turn(3, number=11, channel=2)
    assert rig.mapper.learning is None and rig.mapper.mappings == {11: "p.a"}
    assert rig.mapper.outcome["result"] == "learned"
    assert rig.mapper.outcome["mapping"] == {
        "device": "Knobs",
        "channel": 2,
        "cc": 11,
        "key": "p.a",
        "min": None,
        "max": None,
        "pickup": True,
    }
    rig.mapper.learn("p.a")  # another knob takes its place
    rig.turn(3, number=12)
    assert rig.mapper.mappings == {12: "p.a"}


def test_learn_times_out_after_10_seconds() -> None:
    rig = Rig()
    told = []
    rig.mapper.listeners.append(lambda: told.append(rig.mapper.learning))
    rig.mapper.learn("p.a")
    rig.time = 9.9
    rig.mapper.poll()
    assert rig.mapper.learning is not None
    rig.time = 10.1
    rig.turn(3)
    assert rig.mapper.learning is None and rig.mapper.mappings == {}
    assert rig.mapper.outcome == {"result": "timeout", "key": "p.a"}
    assert told == [{"key": "p.a"}, None]


def test_learning_can_be_cancelled() -> None:
    rig = Rig("Knobs")
    assert not rig.mapper.cancel()
    rig.mapper.learn("p.a")
    assert rig.mapper.cancel()
    assert rig.mapper.learning is None
    assert rig.mapper.outcome == {"result": "cancelled", "key": "p.a"}
    rig.turn(127)
    assert rig.mapper.mappings == {}


def test_notes_and_buttons_run_actions() -> None:
    ran = []
    actions.register_action("go", lambda name="": ran.append(name))
    rig = Rig()
    rig.mapper.learn(action="go", args={"name": "drop"})
    rig.backend.note(90)
    rig.mapper.poll()
    assert ran == []  # the press that teaches does not run it
    for velocity in (0, 90, 0):
        rig.backend.note(velocity)
    rig.mapper.poll()
    assert ran == ["drop"]

    rig.mapper.learn(action="go")
    for value in (10, 127, 100, 0, 127):  # 10 is not a press
        rig.backend.cc(value, number=50)
    rig.mapper.poll()
    assert ran == ["drop", ""]


def test_an_action_that_fails_or_is_unknown_is_only_logged() -> None:
    messages: list[str] = []
    logger.add_log_sink(lambda level, text: messages.append(text) if level == "ERROR" else None)
    try:
        rig = Rig()
        rig.mapper.learn(action="nothing")
        rig.backend.note(90)
        rig.backend.note(90)
        rig.mapper.poll()
    finally:
        logger._log_sinks.clear()
    assert len([text for text in messages if "nothing" in text]) == 1


def test_the_file_round_trips_and_two_devices_map_separately(tmp_path) -> None:
    path = tmp_path / "midi.json"
    actions.register_action("go", lambda **kw: None)
    rig = Rig("Left 20:0", "Right 24:0", path=path)
    rig.mapper.learn("p.a", pickup=False)
    rig.turn(127, name="Left 20:0")
    rig.mapper.learn("p.b", pickup=False, min=1.0, max=2.0)
    rig.turn(127, name="Right 24:0")
    rig.mapper.learn(action="go", args={"x": 1})
    rig.backend.note(1, name="Left 20:0")
    rig.mapper.poll()

    data = json.loads(path.read_text())
    assert data["version"] == 1
    assert [(m["device"], m.get("cc"), m.get("key"), m.get("action")) for m in data["mappings"]] == [
        ("Left", 7, "p.a", None),
        ("Right", 7, "p.b", None),
        ("Left", None, None, "go"),
    ]

    again = Rig("Right 28:0", "Left 32:0", path=path)  # other ALSA numbers
    assert [binding.to_dict() for _, binding in again.mapper.bindings()] == data["mappings"]
    assert again.turn(0, name="Right 28:0") == 5.0 and again.store.get("p.b") == 1.0
    assert again.turn(0, name="Left 32:0") == 0.0
    assert sorted(tmp_path.iterdir()) == [path]


def test_the_file_overrides_the_patch_and_keeps_what_was_unmapped(tmp_path) -> None:
    path = tmp_path / "midi.json"
    rig = Rig(path=path)
    rig.mapper.map(20, "p.a")
    rig.mapper.map(21, "p.b")
    rig.mapper.learn("p.a")
    rig.turn(0, number=30)
    assert rig.mapper.mappings == {30: "p.a", 21: "p.b"}

    assert rig.mapper.remove(key="p.b") == 1
    assert rig.mapper.remove(key="p.b") == 0
    again = Rig(path=path)
    again.mapper.map(20, "p.a")
    again.mapper.map(21, "p.b")
    assert again.mapper.mappings == {30: "p.a"}
    assert again.mapper.remove(key="p.a") == 1
    assert again.mapper.mappings == {}


def test_defaults_that_a_new_patch_drops_are_forgotten() -> None:
    rig = Rig()
    rig.mapper.map(20, "p.a")
    rig.mapper.map(21, "p.b")
    rig.mapper.new_patch_coming()
    rig.mapper.map(20, "p.a")
    rig.mapper.forget_old_defaults()
    assert rig.mapper.mappings == {20: "p.a"}


@pytest.mark.parametrize(
    "text", ["{", '{"version": 2}', '{"version": 1, "mappings": [{"cc": 1}]}', '{"version": 1, "mappings": 3}']
)
def test_a_file_that_cannot_be_read_is_not_written_over(tmp_path, text) -> None:
    path = tmp_path / "midi.json"
    path.write_text(text)
    rig = Rig(path=path)
    rig.mapper.learn("p.a")
    rig.turn(3)
    assert rig.mapper.mappings == {7: "p.a"} and path.read_text() == text


def test_ports_match_by_part_of_a_name_and_fail_quietly() -> None:
    backend = Backend("Launch Control 20:0", "Keys 24:0")
    for wanted, opened in (("all", ["Launch Control", "Keys"]), ("none", []), ("launch", ["Launch Control"])):
        ports = MidiPorts(wanted, backend)
        ports.open()
        ports.open()
        assert ports.devices == opened
    ports = MidiPorts("nosuch", backend)
    ports.open()
    assert ports.devices == [] and ports.read() == []

    ports = MidiPorts("all", backend)
    ports.open()
    backend.ports["Keys 24:0"].broken = True
    backend.cc(1, name="Launch Control 20:0")
    assert [device for device, _ in ports.read()] == ["Launch Control"]
    assert ports.devices == ["Launch Control"] and backend.ports["Keys 24:0"].closed
    ports.close()
    assert backend.ports["Launch Control 20:0"].closed

    class NoMidi:
        def get_input_names(self):
            raise OSError("no sequencer")

    ports = MidiPorts("all", NoMidi())
    ports.open()
    assert ports.devices == []


PATCH = """from oblique import ObliquePatch
from oblique.core.live_api import midi_map, slider
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams

def oblique_patch(width, height):
    speed = slider("speed", max=4.0, default=1.0, group="mine")
    slider("size", max=4.0, default=1.0, group="mine")
    midi_map(20, "mine.speed")
    surface = CalabiYau(CalabiYauParams(width=width, height=height, speed=speed.bind("mine.speed")))
    return ObliquePatch(tick_callback=lambda t: surface)
"""


def test_a_show_opens_the_ports_and_answers_the_methods(tmp_path, monkeypatch) -> None:
    backend = Backend("Knobs")
    monkeypatch.setattr(mido, "get_input_names", backend.get_input_names)
    monkeypatch.setattr(mido, "open_input", backend.open_input)
    monkeypatch.chdir(tmp_path)  # a reload takes the modules under the working folder for the patch's own
    patch = tmp_path / "patch.py"
    patch.write_text(PATCH)
    create_gpu_context().release()
    seen: dict = {}

    def steps(show: Show):
        call = show.server.call
        assert call("midi.list")["devices"] == ["Knobs"]
        assert [m["source"] for m in call("midi.list")["mappings"]] == ["patch"]
        for wrong in ({}, {"key": "mine.size", "action": "go"}, {"action": "go"}, {"key": "mine.size", "min": "x"}):
            with pytest.raises(ObliqueError) as raised:
                call("midi.learn", **wrong)
            assert raised.value.code == "USAGE_ERROR"
        with pytest.raises(ObliqueError) as raised:
            call("midi.learn", key="mine.nope")
        assert raised.value.code == "PARAM_UNKNOWN"

        assert call("midi.learn", key="mine.size", pickup=False)["learning"] == {"key": "mine.size"}
        assert show.server.status["midi"]["learning"] == {"key": "mine.size"}
        backend.cc(127, number=1)
        yield
        assert show.server.status["midi"]["outcome"]["result"] == "learned"
        while show.store.get("mine.size") != 4.0:  # moved over patch time by the show's frames
            yield
        assert json.loads((tmp_path / "midi.json").read_text())["mappings"][0]["cc"] == 1

        patch.write_text(PATCH.replace('midi_map(20, "mine.speed")', 'midi_map(22, "mine.speed")'))
        show.reloader.request()
        yield
        assert show.midi.mappings == {1: "mine.size", 22: "mine.speed"}

        assert call("midi.unmap", key="mine.size") == {"removed": 1}
        seen["done"] = True

    with Show(str(patch), control=False, midi="all") as show:
        loaded = show.load((32, 18))
        script = None
        frames = [0]

        def hook(dt: float) -> None:
            nonlocal script
            frames[0] += 1
            script = script or steps(show)
            try:
                next(script)
            except StopIteration:
                show.quit()
            except BaseException as exc:  # a hook's errors are only logged
                seen["error"] = exc
                show.quit()
            if frames[0] > 200:
                show.quit()

        show.on_frame(hook)
        show.run(HeadlessEngine(loaded.patch, 32, 18), sound=False)

    assert "error" not in seen, seen.get("error")
    assert seen["done"]
    assert backend.ports["Knobs"].closed


def test_the_midi_flag(capsys) -> None:
    patch = str(Path(__file__).resolve().parents[1] / "reference_patches/ref_chain.py")
    assert cli.main(["live", patch, "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["midi"] == "all"
    assert cli.main(["live", patch, "--midi", "launch", "--dry-run"]) == 0
    assert "MIDI inputs: launch" in capsys.readouterr().out


def test_controls_tell_what_moved_and_what_it_does() -> None:
    rig = Rig()
    rig.mapper.map(7, "a")
    assert [(c["cc"], c["key"], c["value"]) for c in rig.mapper.controls()] == [(7, "a", None)]
    rig.turn(100)
    rig.time = 2.0
    rig.turn(30, number=9)
    mapped, free = rig.mapper.controls()
    assert (mapped["key"], mapped["value"], mapped["age"]) == ("a", 100, 2.0)
    assert free == {"device": "Knobs", "channel": 0, "cc": 9, "value": 30, "age": 0.0}
    for number in range(20, 100):
        rig.turn(1, number=number)
    assert len(rig.mapper.controls()) == 13  # the mapped one is still there


def test_the_inputs_can_be_chosen_while_it_runs() -> None:
    ports = MidiPorts("all", Backend("Knobs", "Pads", "Keys 20:0"))
    ports.open()
    first = ports._backend.ports["Knobs"]
    version = ports.version
    ports.listen_to("pads")
    assert ports.devices == ["Pads"] and first.closed and ports.version > version
    assert ports.lost == []  # what was let go is not missing
    assert ports.available() == ["Knobs", "Pads", "Keys"]
    ports.listen_to("none")
    assert ports.devices == [] and ports.state == "none"
    ports.listen_to("Organ")
    assert ports.lost == ["Organ"]
    ports.listen_to("all")
    assert ports.devices == ["Knobs", "Pads", "Keys"]
    ports.close()
