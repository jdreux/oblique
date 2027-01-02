"""A sound or MIDI device that goes away, or is not there, against fake backends."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
import types
from types import SimpleNamespace

import numpy as np
import pytest

from oblique import cli
from oblique.control.audio import audio_state
from oblique.control.show import Show
from oblique.core import oblique_engine, playback
from oblique.core.oblique_engine import ObliqueEngine
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.runner import AudioClock, LiveClock
from oblique.inputs.audio import devices
from oblique.inputs.audio.core.audio_device_input import audio_device_like
from oblique.inputs.audio.sources import AudioDeviceError, DeviceSource, _Resampler, open_source
from oblique.inputs.midi.core.midi_ports import MidiPorts
from oblique.processing.audio_features import AudioFeatures
from oblique.testing.headless_show import HeadlessEngine

RATE = 48_000
BLOCK = 256


class Stream:
    """An input stream that collects sound on a thread, to be read, while its box is plugged in."""

    latency = 0.005

    def __init__(self, card: "Card", finished_callback=None, samplerate=RATE, channels=2, **_):
        self.card, self.finished = card, finished_callback
        self.collected: list[np.ndarray] = []
        self.rate, self.channels = samplerate, channels
        self.active = True
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        n = 0
        while not self._halt.wait(BLOCK / self.rate):
            if not self.card.plugged:
                continue  # as CoreAudio does: the blocks just stop
            t = (np.arange(n, n + BLOCK) / self.rate).astype(np.float32)
            n += BLOCK
            block = np.repeat((0.5 * np.sin(2 * np.pi * 60 * t))[:, None], self.channels, axis=1)
            if self.card.playing is not None:
                block[:, [i for i in range(self.channels) if i not in self.card.playing]] = 0.0
            self.collected.append(block.astype(np.float32))

    @property
    def read_available(self) -> int:
        return BLOCK * len(self.collected)

    def read(self, frames: int) -> tuple[np.ndarray, bool]:
        blocks = [self.collected.pop(0) for _ in range(frames // BLOCK)]
        return np.concatenate(blocks), self.card.overflow

    def abort(self) -> None:
        self._halt.set()
        self.active = False

    stop = close = abort


class Card(types.ModuleType):
    """``sounddevice`` with one box. As PortAudio does, it lists devices anew only on a restart."""

    def __init__(self, plugged: bool = True, name: str = "Fake Box", inputs: int = 2) -> None:
        super().__init__("sounddevice")
        self.plugged = plugged
        self.box, self.inputs = name, inputs
        self.playing: set[int] | None = None  # the channels with sound, None for all
        self.overflow = False
        self.restarts = 0
        self.streams: list[Stream] = []
        self._listed = plugged

    def _terminate(self) -> None:
        for stream in self.streams:
            stream.abort()

    def _initialize(self) -> None:
        self.restarts += 1
        self._listed = self.plugged

    def query_devices(self, device=None, kind=None):
        box = {"name": self.box, "max_input_channels": self.inputs, "default_samplerate": float(RATE), "hostapi": 0}
        if not self._listed:
            if kind:
                raise OSError("no such device")
            return []
        return box if kind else [box]

    def query_hostapis(self):
        return [{"name": "Fake"}]

    def InputStream(self, **options) -> Stream:  # noqa: N802
        if not self.plugged:
            raise OSError("the device is unavailable")
        self.streams.append(Stream(self, **options))
        return self.streams[-1]


@pytest.fixture
def card(monkeypatch):
    fake = Card()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    yield fake
    devices.stop_all()


def until(condition, seconds: float) -> float:
    """Wait for *condition* and return how long it took."""
    started = time.monotonic()
    while not condition():
        assert time.monotonic() - started < seconds, f"not within {seconds} s"
        time.sleep(0.01)
    return time.monotonic() - started


def test_a_pulled_cable_is_lost_within_a_second_and_the_features_come_to_rest(card) -> None:
    source = DeviceSource()
    source.start()
    until(lambda: source.timeline.head_time > 0.3, 2)
    audio = audio_device_like("Fake Box")  # an input over a source of its own
    audio.start()
    features = AudioFeatures(audio)
    until(lambda: audio.timeline.head_time > 0.3, 2)
    assert features.energy > 0.3 and features.bass > 0.3

    card.plugged = False
    assert until(lambda: source.status() == "lost" and audio.source.status() == "lost", 2) < 1.0
    head = audio.timeline.head_time
    time.sleep(4.5)  # the slowest level lets go with a time constant of 1.2 s
    assert audio.timeline.head_time - head > 4.0  # silence runs on in real time
    levels = [features.energy, features.bass, features.mid, features.high, features.kick]
    assert np.isfinite(levels).all() and np.isfinite(features.spectrum).all() and max(levels) < 0.05
    assert audio.read().max() == 0.0

    card.plugged = True
    assert until(lambda: audio.source.status() == "ok" and source.status() == "ok", 3) < 2.0
    assert card.restarts  # the list of devices was made anew
    until(lambda: np.abs(audio.timeline.read_window(audio.timeline.head_time, 1024)).max() > 0.1, 2)
    until(lambda: features.energy > 0.3, 2)


def test_an_error_while_reading_loses_the_device(card, monkeypatch) -> None:
    source = DeviceSource()
    source.start()
    until(lambda: source.timeline.head_time > 0.05, 2)

    def broken(block) -> None:
        raise RuntimeError("bad block")

    real = source.timeline.write
    monkeypatch.setattr(source.timeline, "write", lambda block: broken(block) if block.any() else real(block))
    assert until(lambda: source.status() == "lost", 2) < 1.0


def test_overflows_are_counted_and_are_no_loss(card) -> None:
    source = DeviceSource()
    card.overflow = True
    source.start()
    until(lambda: source.overflows > 5, 2)
    assert source.status() == "ok"


def test_python_is_never_called_by_the_sound_card(card) -> None:
    """A busy Python would answer it too late, and other programs on the same device would hear gaps."""
    options = []
    real = card.InputStream
    card.InputStream = lambda **given: options.append(given) or real(**given)
    source = DeviceSource()
    source.start()
    until(lambda: source.timeline.head_time > 0.05, 2)
    assert options and not any("callback" in given for given in options)


@pytest.mark.parametrize("rate, wanted, block", [(48000, 44100, 512), (44100, 48000, 256), (48000, 44100, 1)])
def test_a_stream_at_another_rate_neither_gains_nor_loses_time(rate, wanted, block) -> None:
    resample, zeros = _Resampler(rate, wanted), np.zeros((block, 1), np.float32)
    blocks = min(60 * rate // block, 20_000)
    given = sum(len(resample(zeros)) for _ in range(blocks))
    assert abs(given - blocks * block * wanted / rate) <= 1


def test_a_stream_at_another_rate_has_no_seams() -> None:
    def tone(rate: int, count: int) -> np.ndarray:
        return np.sin(2 * np.pi * 440 * np.arange(count) / rate)[:, None].repeat(2, axis=1).astype(np.float32)

    resample, stream, out, at = _Resampler(48000, 44100), tone(48000, 48000), [], 0
    for size in [1, 7, 512, 256, 1000] * 27:
        out.append(resample(stream[at : at + size]))
        at += size
    heard = np.concatenate(out)
    assert len(heard) > 44000 * 0.99 and heard.dtype == np.float32
    np.testing.assert_allclose(heard, tone(44100, len(heard)), atol=1e-3)


def test_a_device_missing_at_the_start_is_waited_for_in_a_show_only(card) -> None:
    card.plugged = card._listed = False
    with pytest.raises(RuntimeError, match="Fake"):
        audio_device_like("Fake")
    with pytest.raises(AudioDeviceError):
        DeviceSource()

    devices.set_missing_ok(True)
    audio = audio_device_like("Fake", channels=[0])
    audio.start()
    assert audio.source.status() == "lost" and devices.any_lost()
    until(lambda: audio.timeline.head_time > 0.1, 2)
    assert not audio.timeline.read_window(audio.timeline.head_time, 512).any()
    assert open_source("device:fake").status() == "lost"

    card.plugged = True
    assert until(lambda: audio.source.status() == "ok", 3) < 2.0
    assert audio.source.name == "Fake Box"
    until(lambda: np.abs(audio.timeline.read_window(audio.timeline.head_time, 1024)).max() > 0.1, 2)


class Output:
    """``sd.OutputStream`` that takes each chunk in its own time until ``gone``."""

    latency = 0.0

    def __init__(self, sd: "Speakers") -> None:
        self.sd = sd

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass

    def abort(self) -> None:
        self.sd.unblock.set()

    def write(self, chunk) -> None:
        if self.sd.hang and self.sd.streams == 1:
            self.sd.unblock.wait(20)
            raise self.sd.PortAudioError("aborted")
        if self.sd.broken >= self.sd.streams:
            raise self.sd.PortAudioError("device unavailable")
        time.sleep(len(chunk) / RATE)


class Speakers:
    class PortAudioError(Exception):
        pass

    def __init__(self) -> None:
        self.streams = 0
        self.broken = 0  # the streams up to this one take nothing
        self.none = False
        self.hang = False
        self.unblock = threading.Event()

    def OutputStream(self, **options) -> Output:  # noqa: N802
        if self.none:
            raise self.PortAudioError("no default output")
        self.streams += 1
        return Output(self)


class Song:
    sample_rate = RATE
    num_channels = 1
    chunk_size = 480
    device_name = "song"
    is_live = False
    is_started = True

    def next_chunk(self):
        return np.zeros((480, 1), np.float32)

    read = next_chunk


def playing(monkeypatch) -> tuple[Speakers, SimpleNamespace]:
    speakers = Speakers()
    monkeypatch.setattr(playback, "sd", speakers)
    runner = SimpleNamespace(playback=None, source=None, clock=LiveClock(60), last=None, hold=None)
    playback.play(runner, Song())
    until(lambda: (runner.playback.position() or 0) > 0.1, 2)
    return speakers, runner


def test_a_lost_output_moves_to_the_default_one(monkeypatch) -> None:
    speakers, runner = playing(monkeypatch)
    before = runner.playback.position()
    speakers.broken = 1
    until(lambda: speakers.streams == 2 and not runner.playback.lost, 2)
    until(lambda: runner.playback.position() > before + 0.2, 2)
    assert isinstance(runner.clock, AudioClock)
    runner.playback.stop()


def test_without_an_output_the_show_goes_on_in_real_time(monkeypatch) -> None:
    speakers, runner = playing(monkeypatch)
    t, _ = runner.clock.next()
    runner.last = SimpleNamespace(frame=SimpleNamespace(t=t))
    speakers.none = True
    speakers.broken = 1
    until(lambda: isinstance(runner.clock, LiveClock), 2)
    assert runner.playback.lost and runner.playback.position() is None
    first, _ = runner.clock.next()
    time.sleep(0.05)
    second, _ = runner.clock.next()
    assert first >= t and second - first == pytest.approx(0.05, abs=0.03)
    runner.source = SimpleNamespace(is_live=False, source=SimpleNamespace(status=lambda: "ok"))
    assert audio_state(runner) == "lost"


def test_a_write_that_hangs_does_not_stop_the_clock(monkeypatch) -> None:
    monkeypatch.setattr(playback, "_HUNG_SECONDS", 0.2)
    speakers, runner = playing(monkeypatch)
    speakers.hang = True
    time.sleep(0.4)
    first, _ = runner.clock.next()  # asking for the position is what notices
    until(lambda: speakers.streams == 2 and not runner.playback.lost, 3)
    time.sleep(0.1)
    assert runner.clock.next()[0] > first
    runner.playback.stop()


class Ports:
    """A MIDI backend whose ports can be unplugged without a word from the open ones."""

    def __init__(self, *names: str) -> None:
        self.names = list(names)

    def get_input_names(self) -> list[str]:
        return list(self.names)

    def open_input(self, name: str):
        return SimpleNamespace(iter_pending=lambda: [], close=lambda: None)


def test_midi_inputs_are_lost_and_found_by_name() -> None:
    backend = Ports("Knobs 20:0")
    ports = MidiPorts("all", backend)
    ports.open()
    ports.watch(0.2)
    try:
        assert ports.state == "ok"
        backend.names = []
        assert until(lambda: ports.state == "lost", 2) < 1.0
        assert ports.lost == ["Knobs"] and ports.devices == [] and ports.read() == []
        backend.names = ["Knobs 24:0"]  # ALSA gives it another number
        assert until(lambda: ports.state == "ok", 3) < 2.0
        assert ports.devices == ["Knobs"] and ports.lost == []
    finally:
        ports.close()


def test_a_named_midi_input_missing_at_the_start_is_waited_for() -> None:
    backend = Ports()
    ports = MidiPorts("knob", backend)
    ports.open()
    assert ports.state == "lost" and ports.lost == ["knob"]
    backend.names = ["Knobs"]
    ports.open()
    assert ports.state == "ok"
    assert MidiPorts("all", Ports()).state == "none"


PATCH = """from oblique import ObliquePatch
from oblique.inputs.audio.core.audio_device_input import audio_device_like
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams
from oblique.processing.audio_features import AudioFeatures
from oblique.testing.headless_show import HeadlessEngine

def oblique_patch(width, height):
    audio = audio_device_like("Fake")
    features = AudioFeatures(audio)
    surface = CalabiYau(CalabiYauParams(width=width, height=height, speed=lambda: features.bass))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: surface)
"""


def test_a_show_starts_without_its_device_draws_on_and_reports_it(card, tmp_path, gpu) -> None:
    (tmp_path / "patch.py").write_text(PATCH)
    card.plugged = card._listed = False
    started = time.monotonic()
    states: list[tuple[float, str]] = []
    drawn: list[bool] = []

    with Show(str(tmp_path / "patch.py"), control=False) as show:
        loaded = show.load((32, 18))

        def script(dt: float) -> None:
            now = time.monotonic() - started
            state = show.server.status.get("audio")
            if state and (not states or states[-1][1] != state):
                states.append((now, state))
            card.plugged = 0.5 < now < 2.5
            if now > 4.5:
                show.quit()

        show.on_frame(script)
        show.run(HeadlessEngine(loaded.patch, 32, 18), sound=False, after_frame=lambda r: drawn.append(r.error is None))

    assert [state for _, state in states] == ["lost", "ok", "lost"]
    assert states[1][0] < 2.5 and states[2][0] < 3.5
    assert all(drawn) and len(drawn) > 100
    assert not devices.missing_ok()


def test_audio_required_makes_a_missing_device_an_error(card, tmp_path) -> None:
    (tmp_path / "patch.py").write_text(PATCH)
    card.plugged = card._listed = False
    with pytest.raises(Exception, match="matches pattern 'Fake'"):
        with Show(str(tmp_path / "patch.py"), control=False, audio_required=True) as show:
            show.load((32, 18))


def test_the_flag_reaches_the_plan(capsys) -> None:
    assert cli.main(["live", "projects.demo.demo_audio_file", "--audio-required", "--dry-run"]) == 0
    assert "Audio device: required" in capsys.readouterr().out


def test_audio_required_wants_a_sound_output(monkeypatch) -> None:
    engine = ObliqueEngine(ObliquePatch(audio_output=Song(), tick_callback=lambda t: None))
    engine.audio_required = True
    monkeypatch.setattr(oblique_engine, "output_device_name", lambda: None)
    with pytest.raises(AudioDeviceError, match="--audio-required"):
        engine._start_audio()


# -- closing a show whose output is gone --------------------------------------


def test_stop_ends_a_write_that_hangs_and_looks_for_no_other_output(monkeypatch) -> None:
    speakers, runner = playing(monkeypatch)
    refreshes = []
    monkeypatch.setattr(devices, "refresh", lambda *_: refreshes.append(1))
    speakers.hang = True
    until(lambda: runner.playback._writing_since is not None, 1)
    time.sleep(0.05)
    runner.playback.stop()
    assert not runner.playback._thread.is_alive()
    assert speakers.streams == 1 and not refreshes


def test_a_stream_is_not_closed_while_it_is_being_aborted(monkeypatch) -> None:
    """PortAudio frees a stream on closing it, and its abort goes on using it for up to 100 ms."""
    monkeypatch.setattr(playback, "_HUNG_SECONDS", 0.2)
    aborting, closed_during = threading.Event(), []

    def abort(self) -> None:
        if self.sd.unblock.is_set():
            return  # stopped already
        aborting.set()
        self.sd.unblock.set()  # the write returns at once
        time.sleep(0.2)
        aborting.clear()

    monkeypatch.setattr(Output, "abort", abort)
    monkeypatch.setattr(Output, "__exit__", lambda self, *_: closed_during.append(aborting.is_set()))
    speakers, runner = playing(monkeypatch)
    speakers.hang = True
    time.sleep(0.4)
    runner.playback.position()
    until(lambda: speakers.streams == 2, 3)
    assert closed_during == [False]
    runner.playback.stop()


@pytest.fixture
def exiting(monkeypatch):
    """:mod:`devices` as at the exit of a process, without what other tests left behind."""
    monkeypatch.setattr(devices, "lock", threading.RLock())
    monkeypatch.setattr(devices, "_holders", [])
    monkeypatch.setattr(devices, "_closing", False)
    monkeypatch.setattr(devices, "_refreshed", float("-inf"))
    monkeypatch.setattr(devices, "_EXIT_SECONDS", 0.5)


def test_exit_waits_for_a_refresh_and_allows_no_other(exiting) -> None:
    calls = []
    started = threading.Event()

    def initialize() -> None:
        started.set()
        time.sleep(0.2)
        calls.append("initialized")

    sd = SimpleNamespace(_terminate=lambda: calls.append("terminated"), _initialize=initialize)
    threading.Thread(target=devices.refresh, args=(sd,), daemon=True).start()
    assert started.wait(1)
    assert devices.shut_down(lambda: calls.append("ended"))
    assert calls == ["terminated", "initialized", "ended"]
    assert not devices.refresh(sd) and len(calls) == 3


def test_exit_leaves_portaudio_alone_while_a_thread_is_stuck_in_it(exiting) -> None:
    release, held = threading.Event(), threading.Event()

    def stuck() -> None:
        with devices.lock:
            held.set()
            release.wait(5)

    thread = threading.Thread(target=stuck, daemon=True)
    thread.start()
    assert held.wait(1)
    ended = []
    assert not devices.shut_down(lambda: ended.append(1))
    release.set()
    thread.join(1)

    # A holder that cannot be stopped, as a write that hangs even when it is aborted
    devices.add(SimpleNamespace(stop=lambda: None, lost=True, healthy=False))
    assert not devices.shut_down(lambda: ended.append(1))
    assert not ended


def test_oblique_ends_portaudio_in_the_place_of_sounddevice() -> None:
    """Python exits with a thread inside a refresh: PortAudio must not end before that is over."""
    code = """
import threading, time
import sounddevice as sd
real = sd._lib
class Lib:
    def __getattr__(self, name): return getattr(real, name)
    def Pa_Terminate(self):
        print("terminate", threading.current_thread() is threading.main_thread(), flush=True)
        return 0
    def Pa_Initialize(self):
        print("in", flush=True); time.sleep(0.5); print("out", flush=True)
        return 0
sd._lib = Lib()
import oblique.core.playback
from oblique.inputs.audio import devices
threading.Thread(target=devices.refresh, args=(sd,), daemon=True).start()
time.sleep(0.2)
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    said = [line for line in done.stdout.splitlines() if line.split()[0] in ("terminate", "in", "out")]
    assert done.returncode == 0, done.stderr
    assert said == ["terminate False", "in", "out", "terminate True"]
