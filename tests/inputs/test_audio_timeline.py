"""Audio by time: the ring buffer and the sources."""

import subprocess
import sys
import threading
import types
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from oblique.inputs.audio.sources import DeviceSource, FileSource, SilenceSource, open_source
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.inputs.audio.timeline import ArrayTimeline, AudioTimeline, ChannelView, sample_index

ROOT = Path(__file__).resolve().parents[2]


def ramp(start: int, n: int, channels: int = 2) -> np.ndarray:
    """Frames whose value is their own sample number, counted from 1."""
    return np.repeat(np.arange(start + 1, start + n + 1, dtype=np.float32)[:, None], channels, axis=1)


def test_reads_across_blocks_before_zero_and_past_the_head():
    timeline = AudioTimeline(100, 2, seconds=1.0)
    timeline.write(ramp(0, 30))
    timeline.write(ramp(30, 30))

    assert timeline.head_time == 0.6
    np.testing.assert_array_equal(timeline.read_between(0.2, 0.4), ramp(20, 20))
    np.testing.assert_array_equal(timeline.read_window(0.1, 15)[:, 0], [0] * 5 + list(range(1, 11)))
    np.testing.assert_array_equal(timeline.read_window(0.7, 20)[:, 0], list(range(51, 61)) + [0] * 10)
    assert timeline.read_between(0.5, 0.4).shape == (0, 2)
    assert not timeline.read_window(-5.0, 8).any()


@pytest.mark.parametrize("block", [7, 100, 250])  # wraps mid-block, fills exactly, larger than the buffer
def test_reads_stay_correct_after_the_buffer_wraps(block):
    timeline = AudioTimeline(100, 1, seconds=1.0)
    for start in range(0, block * 40, block):
        timeline.write(ramp(start, block, 1))
    head = block * 40

    assert timeline.head_sample == head
    got = timeline.read_samples(head - 130, head)[:, 0]
    np.testing.assert_array_equal(got[:30], 0)  # no longer held
    np.testing.assert_array_equal(got[30:], ramp(head - 100, 100, 1)[:, 0])


def test_a_reader_never_sees_torn_data():
    timeline = AudioTimeline(1000, 2, seconds=0.5)  # 500 samples, so the writer wraps constantly
    reading, done = threading.Event(), threading.Event()

    def writer() -> None:
        reading.wait(timeout=10)  # or a busy machine may write everything before the first read
        for i in range(4000):
            timeline.write(ramp(i * 64, 64))
        done.set()

    thread = threading.Thread(target=writer)
    thread.start()
    reads = 0
    while not done.is_set():
        reading.set()
        head = timeline.head_sample
        got = timeline.read_samples(head - 400, head)
        held = got[got[:, 0] > 0]
        if len(held):
            np.testing.assert_array_equal(held, ramp(int(held[0, 0]) - 1, len(held)))
        reads += 1
    thread.join()
    assert reads > 0


def test_adjacent_reads_concatenate_exactly():
    source = FileSource(str(ensure_test_audio("sweep")))
    source.advance_to(3.0)
    times = [i / 30 for i in range(91)]

    pieces = [source.timeline.read_between(a, b) for a, b in zip(times, times[1:])]

    np.testing.assert_array_equal(np.concatenate(pieces), source.timeline.read_between(0.0, 3.0))
    assert {len(piece) for piece in pieces} == {1470}
    assert sample_index(2.5 / 100, 100) == 3  # half rounds up


def test_file_source_reads_by_time():
    path = ensure_test_audio("groove")
    data = sf.read(path, dtype="float32", always_2d=True)[0]
    source = FileSource(str(path))

    assert not source.timeline.read_window(10.0, 1024).any()  # nothing before the head moves
    source.advance_to(10.0)
    np.testing.assert_array_equal(source.timeline.read_window(10.0, 1024), data[439_976:441_000])
    source.advance_to(40.0)
    np.testing.assert_array_equal(source.timeline.read_window(10.0, 1024), data[439_976:441_000])  # beyond 30 s
    source.advance_to(5.0)  # seek back
    assert source.timeline.head_time == 5.0
    assert not source.timeline.read_window(10.0, 1024).any()


def test_file_source_past_the_end():
    source = FileSource(str(ensure_test_audio("click120")))
    source.advance_to(9.0)
    assert source.status() == "ok"

    source.advance_to(12.0)

    assert source.timeline.head_time == 12.0
    assert source.status() == "ended"
    assert not source.timeline.read_window(12.0, 1024).any()


def test_open_source(tmp_path):
    assert isinstance(open_source("test:silence"), SilenceSource)
    assert open_source("test:click120").path == str(ensure_test_audio("click120"))
    copy = tmp_path / "take:1.wav"
    copy.write_bytes(ensure_test_audio("click120").read_bytes())
    assert open_source(str(copy)).path == str(copy)

    for spec in ("patch", "test:noise", "device:", "song.mp3", "nonsense"):
        with pytest.raises(ValueError, match="'test:<groove"):
            open_source(spec)
    with pytest.raises(FileNotFoundError):
        open_source("missing.wav")


class _Stream:
    def __init__(self) -> None:
        self.open = True
        self.collected: np.ndarray | None = None
        self.fetched = threading.Event()  # the block before is in the timeline

    @property
    def read_available(self) -> int:
        if self.collected is None:
            self.fetched.set()
            return 0
        return len(self.collected)

    def read(self, frames: int) -> tuple[np.ndarray, bool]:
        block, self.collected = self.collected, None
        return block, False


class FakeSoundDevice(types.ModuleType):
    """One four-channel 48 kHz device. ``push`` has sound captured and waits until it is fetched."""

    def __init__(self) -> None:
        super().__init__("sounddevice")
        self.streams: list = []
        self.device = {"name": "Fake Box", "max_input_channels": 4, "default_samplerate": 48_000.0, "hostapi": 0}
        self.InputStream = self._stream

    def query_devices(self, device=None, kind=None):
        return self.device if kind else [self.device]

    def query_hostapis(self):
        return [{"name": "Fake"}]

    def _stream(self, **options):
        stream = _Stream()
        stream.start = lambda: None
        stream.stop = lambda: None
        stream.close = lambda: setattr(stream, "open", False)
        self.streams.append(stream)
        return stream

    def push(self, frames: np.ndarray) -> None:
        stream = self.streams[-1]
        stream.fetched.clear()
        stream.collected = frames
        assert stream.fetched.wait(2)


@pytest.fixture
def sounddevice(monkeypatch):
    fake = FakeSoundDevice()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    return fake


def test_device_source_writes_what_it_captures(sounddevice):
    source = open_source("device:fake")
    assert isinstance(source, DeviceSource) and not sounddevice.streams
    assert (source.timeline.samplerate, source.timeline.channels) == (48_000, 4)

    source.start()
    sounddevice.push(ramp(0, 256, 4))
    sounddevice.push(ramp(256, 256, 4))
    source.advance_to(100.0)  # live: no effect

    assert source.timeline.head_time == 512 / 48_000
    np.testing.assert_array_equal(source.timeline.read_samples(0, 512), ramp(0, 512, 4))
    source.stop()
    assert not sounddevice.streams[0].open
    source.start()
    assert source.timeline.head_sample == 0  # counted from this start


def test_device_input_reads_and_peeks(sounddevice):
    from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput

    audio = AudioDeviceInput(channels=[1, 2], chunk_size=100)
    with pytest.raises(RuntimeError):
        audio.read()
    audio.start()
    assert audio.chunk_size == 480  # the device's 10 ms latency
    assert audio.peek() is None
    assert audio.read().shape == (480, 2)  # nothing captured: zeros after a timeout

    sounddevice.push(ramp(0, 480 * 6, 4))
    first = audio.read()

    np.testing.assert_array_equal(first, ramp(480 * 2, 480, 2))  # at most 4 chunks behind
    np.testing.assert_array_equal(audio.peek(), ramp(480 * 5, 480, 2))
    assert audio.peek(n_buffers=4).shape == (480 * 4, 2)
    assert audio.timeline.channels == 2
    assert audio.get_channel_audio_input([3]).timeline.read_samples(0, 2880).shape == (2880, 1)
    audio.stop()
    assert not audio.is_started


def test_importing_the_inputs_needs_no_sound_library():
    """An override must work where ``sounddevice`` cannot even be imported (no PortAudio)."""
    code = """
import sys
sys.modules["sounddevice"] = None  # makes "import sounddevice" raise
import oblique
from oblique import AudioDeviceInput, AudioFileInput
from oblique.inputs.audio import override
from oblique.inputs.audio.core import audio_device_like
with override("test:click120"):
    for audio in (AudioDeviceInput(), audio_device_like("Digitakt", channels=[0])):
        audio.start()
        assert audio.read().shape[0] == audio.chunk_size
        audio.stop()
"""
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_channel_view_slices_past_the_head() -> None:
    data = np.arange(20, dtype=np.float32).reshape(10, 2)
    view = ChannelView(ArrayTimeline(data, 10), [1])
    np.testing.assert_array_equal(view.slice(8, 12)[:, 0], [17, 19, 0, 0])
