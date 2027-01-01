"""The main demo goes through its scenes with the kicks, hears tracks by name or a mix, and does not flash."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile

from oblique.core.headless_renderer import HeadlessRenderer
from oblique.inputs.audio import devices, override
from oblique.inputs.device.elektron.machines import get_machine
from oblique.toolkit.check import FLASHES_PER_SECOND, most_swings
from projects.edge import patch as edge
from projects.edge import track
from tests.conftest import create_gpu_context
from tests.inputs.test_device_recovery import Card, until

FPS = 15
START = 4 * track.BAR  # of the drums
LATER = START + 17 * 4 * track.STEP  # in the scene after 16 kicks
IMPORTED = {name: module for name, module in sys.modules.items() if name.startswith("projects.edge")}


@pytest.fixture(scope="module")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("cache")


@pytest.fixture(autouse=True)
def own_sound(cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(cache))
    for name, module in IMPORTED.items():  # a test of reloading forgets them, and .to() looks type hints up there
        monkeypatch.setitem(sys.modules, name, module)
    create_gpu_context().release()


def play(end: float, size: tuple[int, int] = (96, 54), fps: int = FPS, at: dict[float, str] | None = None):
    """Each frame up to *end*, with the scene that it shows. *at* chooses scenes by hand."""
    wanted = sorted((at or {}).items())
    with HeadlessRenderer(edge.oblique_patch, *size) as renderer:
        times = (i / fps for i in range(int(end * fps)))
        for i, frame in enumerate(renderer.iter_frames(times, fps)):
            yield renderer.runner.scene, np.minimum(frame[..., :3], 1.0)  # as it is shown
            if wanted and i / fps >= wanted[0][0]:
                renderer.runner.go(wanted.pop(0)[1], 0.0)


def order(frames) -> list[str]:
    """The scenes in the order they came."""
    seen: list[str] = []
    for scene, _ in frames:
        if not seen or seen[-1] != scene:
            seen.append(scene)
    return seen


def test_the_kicks_lead_through_every_scene_and_no_scene_flashes() -> None:
    means, seen = [], []
    for scene, frame in play(track.BARS * track.BAR):
        seen.append((scene, None))
        means.append(float(frame.mean()))
        assert np.isfinite(frame).all()

    assert order(seen) == ["line", "points", "sums", "line", "bits", "figures", "line", "all", "line"]
    assert 0.003 < min(means[FPS:]) and max(means) < 0.6
    assert most_swings(means, FPS) <= FLASHES_PER_SECOND


def test_a_scene_that_was_chosen_stays() -> None:
    assert order(play(LATER, at={START + 1.0: "bits"})) == ["line", "points", "bits"]


def test_a_mix_alone_plays_the_piece_too(tmp_path: Path) -> None:
    sound, rate = soundfile.read(track.ensure_track(), stop=int(LATER * track.SR))
    mix = tmp_path / "mix.wav"
    soundfile.write(mix, sound[:, :2], rate)

    with override(str(mix)):
        assert order(play(LATER)) == ["line", "points", "sums"]


@pytest.mark.parametrize("name", ["syntakt", "tonverk"])
def test_a_recording_of_another_machine_plays_the_piece_by_its_tracks(name: str, tmp_path: Path) -> None:
    sound, rate = soundfile.read(track.ensure_track(), stop=int(LATER * track.SR))
    machine = get_machine(name)
    other = np.zeros((len(sound), machine.inputs))
    for number in range(1, 7):  # the main mix stays silent
        other[:, list(machine.find(f"track {number}").inputs)] = sound[:, [1 + number]]
    path = tmp_path / f"{name}.wav"
    soundfile.write(path, other, rate)

    with override(str(path)):
        assert edge.sound().machine.name == name
        assert order(play(LATER)) == ["line", "points", "sums"]


@pytest.mark.parametrize(("inputs", "split"), [(20, True), (2, False)])
def test_a_machine_that_sends_only_its_mix_is_heard_as_a_mix(
    inputs: int, split: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "sounddevice", Card(True, "Elektron Syntakt", inputs))
    devices.set_missing_ok(True)  # as in a show
    try:
        with override("device:syntakt"):
            box = edge.sound()
        player = edge.Player(box)
        box.start()
        until(lambda: box.source.timeline.head_time > 0.1, 5.0)
        assert player.split is split
    finally:
        box.stop()
        devices.stop_all()


def test_the_recording_gives_each_track_its_own_sound() -> None:
    sound = track.synthesise()

    assert sound.shape[1] == 12
    heard = np.abs(sound[:, 2:10]).max(axis=0) > 0.01
    assert heard.tolist() == [True] * 6 + [False] * 2
    first_kick = np.flatnonzero(np.abs(sound[:, 2]) > 0.05)[0] / track.SR
    assert first_kick == pytest.approx(START, abs=0.01)


def test_the_points_are_black_or_white_but_for_the_line() -> None:
    *_, (scene, frame) = play(START + 1.0, size=(1280, 720), fps=10)

    assert scene == "points"
    grey = (frame > 0.0) & (frame < 1.0)
    assert grey.mean() < 0.01
    assert 0.1 < (frame >= 1.0).mean() < 0.5


def test_the_light_is_strongest_at_the_line() -> None:
    *_, (scene, frame) = play(6.0, size=(640, 360), fps=10)

    assert scene == "line"
    lit = frame[..., 0] > 0.0
    near, further = [], []
    for row in lit[40:-40]:
        start = int(np.flatnonzero(row)[0]) + 6  # past the line itself
        near.append(row[start : start + 20].mean())
        further.append(row[start + 40 : start + 60].mean())
    assert np.mean(near) > 1.15 * np.mean(further)
