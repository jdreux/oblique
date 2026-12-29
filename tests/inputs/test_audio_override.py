"""Swapping the audio of a patch from outside it."""

import numpy as np
import pytest
import soundfile as sf

from oblique.inputs.audio import override, set_audio_override
from oblique.inputs.audio.core import AudioDeviceInput, AudioFileInput, audio_device_like
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.processing.fft_bands import FFTBands


@pytest.fixture(scope="module")
def click() -> np.ndarray:
    return sf.read(ensure_test_audio("click120"), dtype="float32", always_2d=True)[0]


def test_a_device_patch_runs_on_a_test_signal(click):
    with override("test:click120"):
        device = AudioDeviceInput(device_id=7, chunk_size=256)
        found = audio_device_like("no such box", channels=[0, 1])
        bands = FFTBands(device)

    assert isinstance(device, AudioDeviceInput) and isinstance(found, AudioDeviceInput)
    assert (device.sample_rate, device.num_channels) == (44_100, 2)
    assert device.device_name == str(ensure_test_audio("click120"))
    device.start()
    np.testing.assert_array_equal(device.read(), click[:256])
    np.testing.assert_array_equal(device.read(), click[256:512])
    np.testing.assert_array_equal(device.peek(n_buffers=2), click[:512])
    assert len(bands.process()) == 16
    device.advance_to(20.0)
    assert device.read().shape == (256, 2)  # a device never runs out


def test_requested_channels_wrap_onto_the_source(click):
    with override("test:click120"):
        device = AudioDeviceInput(channels=[2, 3, 10])
    track = device.get_channel_audio_input([11])
    device.start()

    assert (device.num_channels, track.num_channels) == (3, 1)
    chunk = device.read()
    np.testing.assert_array_equal(chunk, click[:256][:, [0, 1, 0]])
    np.testing.assert_array_equal(track.peek(), click[:256][:, [1]])
    assert (device.timeline.channels, track.timeline.channels) == (3, 1)
    track.advance_to(1.0)
    np.testing.assert_array_equal(track.timeline.read_window(1.0, 100), click[44_000:44_100][:, [1]])
    assert track.source is device.source


def test_inputs_under_one_override_share_one_clock(click):
    with override("test:click120"):
        first = AudioFileInput("anything.wav", chunk_size=512)
        second = AudioDeviceInput(chunk_size=256)

    first.start()
    np.testing.assert_array_equal(first.read(), click[:512])
    second.start()  # joining does not rewind the others
    assert first.timeline is second.timeline and first.timeline.head_sample == 512
    second.stop()
    assert first.timeline.head_sample == 512

    first.advance_to(1.0)
    assert second.timeline.head_time == 1.0
    np.testing.assert_array_equal(first.read(), click[44_100:44_612])


def test_two_inputs_reading_do_not_consume_each_other(click):
    with override("test:click120"):
        first, second = AudioFileInput("a.wav"), AudioFileInput("b.wav")
    first.start()
    second.start()
    for i in range(3):
        for audio in (first, second):
            np.testing.assert_array_equal(audio.read(), click[i * 1024 : (i + 1) * 1024])
    assert first.timeline.head_sample == 3072


def test_restart_begins_from_zero(click):
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    audio.start()
    audio.read()
    audio.stop()
    with pytest.raises(RuntimeError):
        audio.read()
    assert audio.peek() is None
    audio.start()
    assert audio.timeline.head_sample == 0
    np.testing.assert_array_equal(audio.read(), click[:1024])


def test_the_head_waits_until_a_chunk_is_played():
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    audio.start()

    chunk = audio.next_chunk()
    assert audio.timeline.head_sample == 0
    audio.played(chunk)
    assert audio.timeline.head_sample == 1024


def test_end_of_file():
    audio = AudioFileInput(str(ensure_test_audio("click120")), chunk_size=300_000)
    audio.start()

    assert [len(audio.read()) for _ in range(3)] == [300_000, 141_000, 0]


def test_setting_and_clearing_the_override():
    silence, click_path = str(ensure_test_audio("silence")), str(ensure_test_audio("click120"))
    with pytest.raises(ValueError):
        set_audio_override("nonsense")
    set_audio_override(click_path)
    try:
        with override("patch"):
            assert AudioFileInput(silence).file_path == silence
        with override(None):
            assert AudioFileInput(silence).file_path == click_path
    finally:
        set_audio_override(None)
    assert AudioFileInput(silence).file_path == silence
