"""A show that follows the clock and the patterns of a sequencer, with a fake port in its place."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import mido
import pytest

from oblique import ObliquePatch, Scene
from oblique.control import actions
from oblique.control.show import Show
from oblique.core.midi_mapper import MidiMapper
from oblique.core.param_store import ParamStore
from oblique.core.scenes import pattern_name, program_of
from oblique.testing.headless_show import HeadlessEngine
from tests.conftest import create_gpu_context
from tests.control.test_midi import Backend

PATCH = """from oblique import BeatClock, ObliquePatch, Scene
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams

beat = BeatClock(bpm=77)

def oblique_patch(width, height):
    def cube(name):
        return RotatingCube(RotatingCubeParams(width=width, height=height, name=name, speed=lambda: beat.beat))
    return ObliquePatch(scenes={
        "one": Scene(cube("one"), pattern="A01"),
        "two": Scene(cube("two"), pattern=["A02", "B01"], fade_s=0),
        "three": cube("three"),
    })
"""


def test_pattern_names() -> None:
    assert [program_of(name) for name in ("A01", "a1", "A16", "B01", "H16", 5)] == [0, 0, 15, 16, 127, 5]
    assert all(program_of(pattern_name(program)) == program for program in range(128))
    for wrong in ("I01", "A17", "A00", "", 128, -1, True, None):
        with pytest.raises(ValueError, match="A01"):
            program_of(wrong)


def test_a_pattern_belongs_to_one_scene() -> None:
    module = object()
    assert Scene(module, pattern=("A01", 16)).programs == (0, 16)
    with pytest.raises(ValueError, match="H17"):
        Scene(module, pattern="H17")
    with pytest.raises(ValueError, match="A02"):
        ObliquePatch(scenes={"a": Scene(module, pattern=["A01", "A02"]), "b": Scene(module, pattern=1)})


def test_a_program_change_can_be_learned_for_an_action(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(actions, "_actions", {})
    ran, unmapped = [], []
    actions.register_action("go", lambda **args: ran.append(args))
    queue: list = []
    ports = type("Ports", (), {"read": lambda self: [queue.pop(0) for _ in range(len(queue))]})()
    store = ParamStore()
    store.register("a", group="p", default=0.0, min=0.0, max=1.0)
    mapper = MidiMapper(store)
    mapper.set_input(ports)
    mapper.load(tmp_path / "midi.json")
    mapper.on_program = lambda device, program: unmapped.append((device, program))

    def send(program: int, channel: int = 9) -> None:
        queue.append(("Tonverk", mido.Message("program_change", program=program, channel=channel)))
        mapper.poll()

    mapper.learn("p.a")
    send(3)  # not for a value
    assert mapper.learning is not None
    mapper.learn(action="go", args={"name": "drop"})
    send(3)
    assert mapper.outcome["mapping"]["program"] == 3
    send(3)
    send(3)
    assert ran == [{"name": "drop"}] * 2
    send(4)
    send(3, channel=1)
    assert unmapped == [("Tonverk", 3), ("Tonverk", 4), ("Tonverk", 3)]

    entry = json.loads((tmp_path / "midi.json").read_text())["mappings"][0]
    assert (entry["program"], entry["channel"], entry["action"]) == (3, 9, "go")
    again = MidiMapper(store)
    again.load(tmp_path / "midi.json")
    assert again.bindings()[0][1].control.kind == "program"


def _play_script(show: Show, script: Iterator[None], seen: dict) -> None:
    """Goes on with *script* once a frame, and ends the show with it or after 300 frames."""
    frames = [0]

    def hook(dt: float) -> None:
        frames[0] += 1
        try:
            next(script)
        except StopIteration:
            show.quit()
        except BaseException as exc:  # a hook's errors are only logged
            seen["error"] = exc
            show.quit()
        if frames[0] > 300:
            show.quit()

    show.on_frame(hook)


def test_a_show_follows_the_gear(tmp_path, monkeypatch) -> None:
    backend = Backend("Knobs", "Tonverk")
    monkeypatch.setattr(mido, "get_input_names", backend.get_input_names)
    monkeypatch.setattr(mido, "open_input", backend.open_input)
    monkeypatch.chdir(tmp_path)
    clock = {"now": 100.0}
    monkeypatch.setattr("oblique.control.features.midi.perf_counter", lambda: clock["now"])
    patch = tmp_path / "patch.py"
    patch.write_text(PATCH)
    create_gpu_context().release()
    seen: dict = {}

    def send(kind: str, name: str = "Tonverk", **values) -> None:
        backend.ports[name].queue.append(mido.Message(kind, **values))

    def play(ticks: int):
        """One tick a frame, at 125 beats a minute."""
        for _ in range(ticks):
            clock["now"] += 0.02
            send("clock")
            yield

    def steps(show: Show):
        def gear_status():
            return show.server.status.get("gear")

        assert [scene["patterns"] for scene in show.server.call("scene.list")] == [["A01"], ["A02", "B01"], []]
        assert gear_status() is None and show.runner.gear is None

        send("program_change", name="Knobs", program=1)  # with no clock, from any device
        yield
        yield
        assert show.runner.scene == "two" and gear_status()["pattern"] == "A02"
        send("program_change", program=0)
        send("start")
        yield from play(49)
        assert show.runner.scene == "one"
        gear = show.runner.gear
        assert gear.beat == pytest.approx(48.5 / 24, abs=0.05) and gear.bpm == pytest.approx(125.0, abs=0.1)
        assert show.runner.last.frame.gear.playing
        assert gear_status() == {
            "device": "Tonverk",
            "bpm": 125.0,
            "playing": True,
            "synced": True,
            "pattern": "A01",
        }
        ahead, show.runner.av_offset = gear.beat, 0.12  # a quarter of a beat
        yield from play(1)
        assert show.runner.gear.beat == pytest.approx(ahead + 0.25 + 1 / 24, abs=0.02)

        send("program_change", name="Knobs", program=1)  # not the gear that plays
        send("program_change", program=40)  # no scene asks for it
        yield from play(2)
        assert show.runner.scene == "one" and gear_status()["pattern"] == "C09"
        send("program_change", program=16, channel=5)
        yield from play(2)
        assert show.runner.scene == "two"

        send("stop")
        yield from play(2)
        assert gear_status()["playing"] is False
        clock["now"] += 1.0
        yield
        yield
        assert gear_status()["synced"] is False
        seen["done"] = True

    with Show(str(patch), control=False, midi="all") as show:
        loaded = show.load((32, 18))
        _play_script(show, steps(show), seen)
        show.run(HeadlessEngine(loaded.patch, 32, 18), sound=False)

    if "error" in seen:
        raise seen["error"]
    assert seen["done"]
