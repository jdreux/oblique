"""An Elektron machine by the names of its channels, against a fake sound card and recordings."""

from __future__ import annotations

import sys
import time

import numpy as np
import pytest
import soundfile

from oblique import AudioFeatures, Hits, elektron
from oblique.control.show import Show
from oblique.core.errors import ObliqueError, collect_warnings
from oblique.inputs.audio import devices, override
from oblique.inputs.device.elektron.machines import MACHINES, get_machine, identify
from oblique.testing.headless_show import HeadlessEngine
from oblique.toolkit import list_machines
from tests.inputs.test_device_recovery import Card, until

RATE = 48_000
PATCH = """
from oblique import ObliquePatch, elektron
from oblique.modules.generative.shapes import ShapesModule, ShapesParams

def oblique_patch(width, height):
    box = elektron(names={"kick": "track 1"})
    ring = ShapesModule(ShapesParams(width=width, height=height, intensity=lambda: box["kick"].level))
    return ObliquePatch(audio_output=box, tick_callback=lambda t: ring)
"""


@pytest.fixture
def plug_in(monkeypatch):
    """Put a card with the machine's name and channels in place of the sound system."""

    def plug(name: str, inputs: int, plugged: bool = True) -> Card:
        card = Card(plugged, name, inputs)
        monkeypatch.setitem(sys.modules, "sounddevice", card)
        devices.set_missing_ok(True)  # as in a show
        return card

    yield plug
    devices.stop_all()


def recording(path, channels: int, hits: dict[int, list[float]], seconds: float = 4.0) -> str:
    """A WAV with decaying tones at the times of *hits* on their channels."""
    sound = np.zeros((int(seconds * RATE), channels), np.float32)
    t = np.arange(int(0.15 * RATE)) / RATE
    tone = 0.6 * np.sin(2 * np.pi * 110 * t) * np.exp(-t / 0.04)
    for channel, times in hits.items():
        for at in times:
            start = int(at * RATE)
            sound[start : start + len(tone), channel] += tone
    soundfile.write(path, sound, RATE)
    return str(path)


def heard(box, seconds: float) -> None:
    box.advance_to(seconds)


@pytest.mark.parametrize("machine", MACHINES, ids=lambda machine: machine.name)
def test_every_input_of_a_machine_has_one_channel_and_every_name_one_meaning(machine) -> None:
    inputs = [index for channel in machine.channels for index in channel.inputs]
    assert inputs == list(range(machine.inputs))
    for channel in machine.channels:
        for name in (channel.name, channel.label, *channel.aliases):
            assert machine.find(name) is channel, name


def test_the_tables_match_the_totals_of_the_manual() -> None:
    assert {machine.name: machine.inputs for machine in MACHINES} == {
        "tonverk": 36,
        "digitakt 2": 42,
        "digitone 2": 42,
        "syntakt": 20,
        "digitakt": 12,
        "digitone": 8,
        "analog rytm": 12,
        "analog four": 8,
        "analog heat": 4,
    }
    tonverk = get_machine("Tonverk")
    assert tonverk.find("Track_08").inputs == (16, 17)
    assert tonverk.find("bus 4").inputs == (24, 25)
    assert get_machine("syntakt").find("track 12").inputs == (13,)


@pytest.mark.parametrize(
    ("device", "machine"),
    [
        ("Elektron Digitakt II", "digitakt 2"),
        ("Digitakt", "digitakt"),
        ("Elektron Digitone Keys", "digitone"),
        ("Digitone II", "digitone 2"),
        ("Elektron Analog Rytm MKII", "analog rytm"),
        ("Analog Keys", "analog four"),
        ("Analog Heat +FX", "analog heat"),
        ("MacBook Pro Microphone", None),
        ("Wheatstone Interface", None),
    ],
)
def test_a_machine_is_known_by_its_device_name(device, machine) -> None:
    found = identify(device)
    assert (found and found.name) == machine


def test_a_first_generation_machine_is_not_taken_for_its_successor(plug_in) -> None:
    plug_in("Elektron Digitakt II", 42)
    assert elektron("digitakt").state == "waiting"
    assert elektron("digitakt 2").state == "ok"


def test_a_name_that_no_machine_has_is_an_error_that_lists_the_names() -> None:
    with pytest.raises(ObliqueError, match="opsix") as caught:
        elektron("opsix")
    assert caught.value.code == "AUDIO_SOURCE_INVALID" and "tonverk" in caught.value.hint
    with override("test:silence"):
        with pytest.raises(ObliqueError, match="track 13") as caught:
            elektron("syntakt")["track 13"]
        assert "track 12" in caught.value.hint
        with pytest.raises(ObliqueError, match="bus 9"):
            elektron(names={"drums": "bus 9"})


def test_a_recording_of_the_machine_is_split_into_its_tracks(tmp_path) -> None:
    kicks, snares = [0.5, 1.0, 1.5, 2.0], [0.75, 1.75]
    path = recording(tmp_path / "tonverk.wav", 36, {2: kicks, 3: kicks, 5: snares})
    with override(path):
        box = elektron(names={"kick": "track 1"})
        assert box.machine.name == "tonverk" and box.state == "stand-in"
        heard(box, 2.1)
        assert (box["kick"].count, box["track 2"].count, box["track 3"].count) == (4, 2, 0)
        assert box["kick"].age == pytest.approx(0.1, abs=0.02)
        assert box["track 2"].hits[:3] == [pytest.approx(0.35, abs=0.02), pytest.approx(1.35, abs=0.02), 99.0]
        assert 0.3 < box["kick"].hit < 0.6 and box["track 3"].level == 0.0
        assert box["kick"].bind("count")() == 4.0


def test_a_channel_is_an_input_for_any_operator(tmp_path) -> None:
    path = recording(tmp_path / "syntakt.wav", 20, {4: [0.5, 1.0]})
    with override(path):
        box = elektron("syntakt")
        assert [track.name for track in box.tracks] == [f"track {n}" for n in range(1, 13)]
        heard(box, 1.1)
        assert AudioFeatures(box["track 3"]).energy > 0.0
        assert AudioFeatures(box["track 4"]).energy == 0.0
        assert Hits(box["track 3"]).count == 2
        assert box["track 3"].num_channels == 1


def test_with_another_track_every_channel_is_the_whole_sound() -> None:
    with override("test:groove"):
        box = elektron("syntakt")
        heard(box, 4.0)
        assert box["track 1"].level == box["track 12"].level > 0.0


def test_outside_a_show_it_is_silent_and_says_how_to_hear_it() -> None:
    with collect_warnings() as warnings:
        box = elektron("tonverk")
    assert "--audio" in warnings[0].hint
    assert box["track 1"].level == 0.0 and not box.is_live


def test_a_plugged_in_machine_is_heard_by_track(plug_in) -> None:
    card = plug_in("Elektron Tonverk", 36)
    card.playing = {4, 5}  # inputs 5 and 6 of the manual: track 2
    box = elektron(names={"snare": "track 2"})
    box.start()
    until(lambda: box["snare"].level > 0.1, 5.0)
    assert box["track 1"].level == 0.0 and box["main"].level == 0.0
    described = box.describe()
    assert (described["machine"], described["device"], described["state"]) == ("tonverk", "Elektron Tonverk", "ok")
    sounding = [channel for channel in described["channels"] if channel["level"] > 0]
    assert [(channel["name"], channel["names"]) for channel in sounding] == [("track 2", ["snare"])]
    box.stop()


def test_a_machine_plugged_in_later_is_heard_by_its_names(plug_in) -> None:
    card = plug_in("Elektron Syntakt", 20, plugged=False)
    box = elektron()
    box.start()
    assert box["track 1"].level == 0.0 and (box.machine, box.state) == (None, "waiting")
    card.playing = {2}
    card.plugged = True
    until(lambda: box["track 1"].level > 0.1, 10.0)
    assert box.machine.name == "syntakt" and box["track 2"].level == 0.0
    box.stop()


def test_a_machine_that_sends_only_its_mix_leaves_the_tracks_silent(plug_in) -> None:
    plug_in("Elektron Tonverk", 2)
    box = elektron("tonverk")
    box.start()
    until(lambda: box["main"].level > 0.1, 5.0)
    assert box["track 1"].level == 0.0 and box.state == "partial"
    box.stop()


def test_a_name_of_another_machine_is_silent_on_this_one(plug_in) -> None:
    plug_in("Elektron Digitakt", 12)
    box = elektron()
    box.start()
    until(lambda: box["track 1"].level > 0.1, 5.0)
    assert box["bus 1"].level == 0.0
    box.stop()


def test_a_show_lists_the_machine_and_a_new_name_does_not_interrupt_it(plug_in, tmp_path) -> None:
    card = plug_in("Elektron Tonverk", 36)
    file = tmp_path / "patch.py"
    file.write_text(PATCH)
    show = Show(str(file), control=False)
    seen: dict = {}

    def frame(result) -> None:
        assert result.error is None, result.error
        n = seen["n"] = seen.get("n", 0) + 1
        machines = show.server.call("machine.list")
        if n == 60:
            seen["first"] = machines
            file.write_text(PATCH.replace('"kick"', '"drum"'))
            show.reloader.request()
        if n > 60 and "drum" in machines[0]["channels"][1]["names"]:
            seen["second"] = machines
            show.quit()
        assert n < 2000

    with show:
        show.load((64, 36))
        show.run(HeadlessEngine(show.loaded.patch, 64, 36, sound=True), python=True, after_frame=frame)

    assert seen["first"][0]["channels"][1]["names"] == ["kick"]
    assert seen["second"][0]["channels"][1]["level"] > 0.0
    assert len(card.streams) == 1
    assert not card.streams[0].active  # closed with the show


def test_a_patch_that_plays_something_else_still_hears_the_machine(plug_in, tmp_path) -> None:
    card = plug_in("Elektron Tonverk", 36)
    file = tmp_path / "patch.py"
    file.write_text(PATCH.replace("audio_output=box, ", ""))
    levels: list[float] = []

    def frame(result) -> None:
        assert result.error is None, result.error
        levels.append(show.server.call("machine.list")[0]["channels"][1]["level"])
        if levels[-1] > 0.1 or len(levels) > 2000:
            show.quit()

    show = Show(str(file), control=False)
    with show:
        show.load((64, 36))
        show.run(HeadlessEngine(show.loaded.patch, 64, 36, sound=True), after_frame=frame)
    assert levels[-1] > 0.1
    assert not card.streams[0].active


@pytest.mark.extended
def test_sixteen_tracks_can_be_followed_at_60_frames_a_second(tmp_path) -> None:
    """A wide bound, for a slow container: the frame has 16 ms."""
    path = recording(tmp_path / "digitakt2.wav", 42, {2 * n: [0.2 * n] for n in range(1, 17)})
    with override(path):
        box = elektron("digitakt 2")
        started = time.perf_counter()
        for frame in range(120):
            heard(box, frame / 60)
            assert len([track.hit for track in box.tracks]) == 16
        assert (time.perf_counter() - started) / 120 < 0.012


def test_the_list_says_which_machine_is_plugged_in(plug_in) -> None:
    plug_in("Elektron Syntakt", 20)
    result = list_machines()
    assert [machine["name"] for machine in result.machines if machine["device"]] == ["syntakt"]
    only = list_machines(machine="tonverk")
    assert only.machines[0]["channels"][1] == {
        "name": "track 1",
        "label": "AUDIO TRACK 1 L-R",
        "kind": "track",
        "inputs": [3, 4],
    }
    assert "not tried on a machine" in only.summary()
