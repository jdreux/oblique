"""What frames hear against what the speakers play, on a fake sound card and a real runner."""

import json
import tomllib
from time import perf_counter, sleep
from types import SimpleNamespace

import numpy as np
import pytest

from oblique import AudioFeatures, BaseAVParams, ObliquePatch, cli
from oblique.core import av_config, playback, renderer
from oblique.core.calibrate import ClickFlash, _Keys, click_patch
from oblique.core.errors import ObliqueError
from oblique.core.playback import AudioPlayback
from oblique.core.runner import AudioClock, FrameRunner, LiveClock
from oblique.core.targets import read_pixels
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from tests.core.test_pacing import RATE, Card
from tests.utils.waiting import wait_until

SIZE = (8, 4)
HOP = 256 / RATE
LATENCY = 0.04


@pytest.fixture
def make(gpu):
    renderer.set_ctx(gpu)
    made = []

    def build(patch, clock=None, **options) -> FrameRunner:
        made.append(FrameRunner(patch, clock or LiveClock(), ctx=gpu, size=SIZE, **options))
        return made[-1]

    yield build
    for each in made:
        each.release()
    renderer.cleanup_shader_cache()
    renderer.cleanup_texture_cache()


def _listen(make, monkeypatch, seconds: float, offset: float = 0.0, latency: float = LATENCY):
    """
    Play the click track for *seconds* through a card with *latency*, drawing 60 frames a second.

    Returns the card, per frame ``(now, audio_time, clicks found)`` and the runner.
    """
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    features = AudioFeatures(audio)
    flash = ClickFlash(BaseAVParams(*SIZE), features)
    clicks = []

    def tick(t):
        clicks.append(features.hat_count)  # in the frame, so up to its audio_time
        return flash

    run = make(ObliquePatch(audio_output=audio, tick_callback=tick), source=audio)

    time = [50.0]
    card = Card(time, chunks=int(seconds * RATE / 1024))
    card.rate, card.latency, card.sent = 1.0, latency, []
    write = card.write

    def record(chunk) -> None:
        card.sent.append(np.array(chunk))
        write(chunk)

    card.write = record
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    audio.start()
    run.playback = AudioPlayback(audio, now=lambda: time[0])
    run.clock = AudioClock(run.playback.position, 60, now=lambda: time[0])
    run.av_offset = offset
    frames = []

    def step():
        result = run.step()
        assert result.error is None
        frames.append((time[0], result.frame.audio_time, clicks[-1]))
        return result.frame.t, result.frame.dt

    card.clock = SimpleNamespace(next=step)
    run.playback._run()  # on this thread, with the card drawing the frames
    return card, frames, run


class QuickCard:
    """A sound card that takes a chunk every 2 ms."""

    latency = 0.01

    def __init__(self) -> None:
        self.sent: list[np.ndarray] = []

    def __call__(self, **settings):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass

    def write(self, chunk) -> None:
        sleep(0.002)
        self.sent.append(np.array(chunk))


def test_seek_moves_the_sound_and_what_is_heard_both_ways(make, monkeypatch) -> None:
    card = QuickCard()
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    flash = ClickFlash(BaseAVParams(*SIZE), AudioFeatures(audio))
    run = make(ObliquePatch(audio_output=audio, tick_callback=lambda t: flash))
    playback.play(run, audio)
    length = audio.source.length / audio.sample_rate

    def goes_on_from(t: float) -> None:
        card.sent.clear()
        playback.seek(run, t)
        first = run.step()
        assert first.error is None and first.frame.t == pytest.approx(t, abs=0.3)
        assert first.frame.audio_time == pytest.approx(first.frame.t, abs=0.3)
        deadline = perf_counter() + 5
        while run.step().frame.t < t + 0.2:
            assert perf_counter() < deadline
            sleep(0.002)
        at = round(t * audio.sample_rate)
        wanted = audio.source.timeline.slice(at, at + audio.chunk_size)
        # The first may still be of the playback before
        assert any(np.array_equal(chunk, wanted) for chunk in card.sent[:2])

    try:
        goes_on_from(5.0)
        goes_on_from(1.0)
        playback.seek(run, length - 0.1)
        run.playback.join(5)
        assert run.playback.position() is None  # the track has ended
        goes_on_from(2.0)

        card.write = None  # the sound card is gone: time goes on from there all the same
        playback.seek(run, 4.0)
        run.playback.join(5)
        assert run.step().frame.t == pytest.approx(4.0, abs=0.3)
        playback.seek(run, 1.0)
        assert run.playback is None and run.step().frame.t == 1.0
    finally:
        if run.playback is not None:
            run.playback.stop()


def test_a_show_that_stands_still_goes_on_from_there(make, monkeypatch) -> None:
    card = QuickCard()
    monkeypatch.setattr(playback.sd, "OutputStream", card)
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    flash = ClickFlash(BaseAVParams(*SIZE), AudioFeatures(audio))
    run = make(ObliquePatch(audio_output=audio, tick_callback=lambda t: flash))
    playback.play(run, audio)

    def draws() -> list[float]:
        """The times of the next five steps that drew a frame."""
        frames = []
        for _ in range(5):
            before = run.last.frame
            if (frame := run.step().frame) is not before:
                assert frame.dt == 0.0 and frame.index == before.index + 1
                frames.append(frame.t)
        return frames

    try:
        wait_until(lambda: run.step().frame.t > 0.5)
        at = run.last.frame
        playback.hold(run)
        assert run.playback is None
        card.sent.clear()
        assert draws() == [] and run.last.frame is at
        run.redraw()
        assert draws() == [at.t] * 3 and run.last.frame.audio_time == at.audio_time
        run.size = (32, 18)
        assert draws() == [at.t] and run.present.size == (32, 18)
        assert card.sent == []

        playback.go_on(run)
        assert run.step().frame.t == pytest.approx(at.t, abs=0.3)
        wait_until(lambda: run.step().frame.t > at.t + 0.2)
        first = round(at.t * audio.sample_rate)
        np.testing.assert_array_equal(card.sent[0], audio.source.timeline.slice(first, first + audio.chunk_size))

        playback.hold(run)
        playback.seek(run, 5.0)
        assert draws() == [5.0] * 3 and run.playback is None
        playback.play(run, audio)  # as a reload with another track does
        assert draws() == [0.0] * 3 and run.playback is None
        length = audio.source.length / audio.sample_rate
        playback.seek(run, length - 0.05)
        playback.go_on(run)
        run.playback.join(5)
        assert run.step().frame.t >= length - 0.06  # also if it is over before the first frame
        playback.hold(run)
        ended = run.last.frame.t
        playback.go_on(run)
        assert run.playback is None and run.step().frame.t == ended  # time goes on, and the track does not begin again
    finally:
        if run.playback is not None:
            run.playback.stop()


def test_the_analysis_follows_what_is_heard_through_40_ms_of_latency(make, monkeypatch) -> None:
    card, frames, _ = _listen(make, monkeypatch, 3)
    now, audio_time, clicks = (np.array(column) for column in zip(*frames))
    heard = now - card.opened - LATENCY  # what leaves the speakers at each frame
    playing = heard > 0

    assert np.abs(audio_time - heard)[playing].max() < HOP
    # Each click is found as it is heard: within the two hops detection takes and a frame, never before.
    late = heard[1:][np.diff(clicks) > 0] - 0.5 * np.arange(clicks[-1])
    assert len(late) >= 6 and late.min() > -HOP and late.max() < 2 * HOP + 1 / 60


def test_the_offset_shifts_audio_time_by_exactly_its_value(make, monkeypatch) -> None:
    plain = np.array([frame[1] for frame in _listen(make, monkeypatch, 2)[1]])
    for offset in (0.03, -0.2):
        shifted = np.array([frame[1] for frame in _listen(make, monkeypatch, 2, offset)[1]])
        assert shifted - plain == pytest.approx(offset, abs=1e-9)


def test_an_offset_ahead_of_playback_leaves_what_the_card_gets_unbroken(make, monkeypatch) -> None:
    card, frames, run = _listen(make, monkeypatch, 2, offset=0.2)
    sent = np.concatenate(card.sent)
    timeline = run.source.source.timeline

    assert np.array_equal(sent, timeline.data[: len(sent)])
    assert frames[-1][1] > len(sent) / RATE  # the picture did run ahead of what was sent
    assert timeline.head_time >= frames[-1][1] - 1 / RATE


def test_audio_time_before_zero_hears_nothing_until_the_file_starts(make, monkeypatch) -> None:
    card, frames, _ = _listen(make, monkeypatch, 2, offset=-0.3)
    now, audio_time, clicks = (np.array(column) for column in zip(*frames))

    assert audio_time[0] < -0.3 and clicks[audio_time < 0].max() == 0
    # The click at time zero and the next are still found, 0.3 s late.
    found = (now - card.opened - LATENCY)[1:][np.diff(clicks) > 0]
    assert found[:2] == pytest.approx([0.3, 0.8], abs=2 * HOP + 1 / 60)


def test_audio_time_does_not_go_back_when_playback_ends(make, monkeypatch) -> None:
    card, frames, run = _listen(make, monkeypatch, 1, latency=0.005)
    card.draw_until(card.time[0] + 1)
    audio_time = np.array([frame[1] for frame in frames])

    assert np.diff(audio_time).min() >= 0.0
    assert audio_time[-1] == pytest.approx(card.frames[-1][1])  # no card, no latency: t


def test_a_device_is_analysed_late_but_never_early(make, gpu) -> None:
    source = SimpleNamespace(is_live=True, input_latency=0.01, timeline=SimpleNamespace(head_time=3.0))
    black = ClickFlash(BaseAVParams(*SIZE), SimpleNamespace(hat_times=[]))
    run = make(ObliquePatch(tick_callback=lambda t: black), source=source)
    run.playback = SimpleNamespace(latency=0.02)

    for offset, audio_time, delay in ((0.0, 3.0, 0.0), (0.1, 3.0, 0.0), (-0.25, 2.75, 0.25)):
        run.av_offset = offset
        result = run.step()
        assert (result.frame.audio_time, result.frame.audio_delay) == (audio_time, delay)
        assert result.stats.audio_lag_ms == pytest.approx(30.0)


def test_operators_on_a_device_keep_the_delay(make) -> None:
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    audio.source.live = True  # a device whose 1.2 seconds are already captured
    audio.source.timeline.seek(int(1.2 * RATE))
    features = AudioFeatures(audio)
    flash = ClickFlash(BaseAVParams(*SIZE), features)
    last = []

    def tick(t):
        last.append(features.hat_times[-1])
        return flash

    run = make(ObliquePatch(tick_callback=tick), source=audio)
    run.step()
    run.av_offset = -0.4
    run.step()
    assert last == pytest.approx([1.0, 0.5], abs=0.015)  # a click is found within a few hops


# -- stored offsets --------------------------------------------------------------


def test_offsets_are_stored_per_device_and_the_rest_of_the_file_is_kept() -> None:
    path = av_config.config_path()
    assert av_config.stored_offset_ms("Speakers") == 0.0

    path.parent.mkdir(parents=True)
    path.write_text('# mine\ntheme = "dark"\n\n[av_offset_ms]  # per output\nSpeakers = 5\n\n[other]\nx = 1\n')
    odd = 'Jo\'s "USB" [2] \\ \x7f é = #'
    av_config.store_offset_ms("Speakers", -15)
    av_config.store_offset_ms(odd, 20)
    av_config.store_offset_ms(odd, 25)

    text = path.read_text()
    assert text.startswith('# mine\ntheme = "dark"\n') and text.endswith("\n[other]\nx = 1\n")
    assert tomllib.loads(text)["av_offset_ms"] == {"Speakers": -15.0, odd: 25.0}
    assert av_config.stored_offset_ms(odd) == 25.0


@pytest.mark.parametrize("content", ["av_offset_ms = { Speakers = 1 }\n", "not toml [\n", "av_offset_ms = 3\n"])
def test_a_file_that_cannot_be_edited_is_left_alone(content: str) -> None:
    path = av_config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(content)

    with pytest.raises(ObliqueError) as raised:
        av_config.store_offset_ms("Speakers", 5)
    assert raised.value.code == "IO_ERROR" and path.read_text() == content
    assert av_config.stored_offset_ms("Speakers") in (0.0, 1.0)


# -- calibrate and the flag --------------------------------------------------------


def test_calibrate_flashes_twice_a_second(make) -> None:
    patch = click_patch(*SIZE)
    run = make(patch, source=patch.audio_output)
    times = iter(np.arange(0.0, 3.0, 1 / 60))
    run.clock = LiveClock(now=lambda: next(times))
    lit = []
    for _ in range(170):
        result = run.step()
        lit.append(read_pixels(result.texture)[0, 0, 0] > 0.5)

    starts = np.flatnonzero(np.diff(np.array(lit, dtype=int)) == 1) / 60
    assert np.diff(starts) == pytest.approx(0.5, abs=0.04) and len(starts) >= 4
    assert patch.audio_output.source.length == 300 * RATE  # five minutes of clicks


def test_calibrate_keys_move_the_offset_and_only_enter_keeps_it(monkeypatch) -> None:
    import glfw

    monkeypatch.setattr(glfw, "set_window_title", lambda window, title: None)
    stopped = []
    engine = SimpleNamespace(window=None, runner=SimpleNamespace(av_offset=0.01), stop=lambda: stopped.append(1))
    keys = _Keys(engine)
    monkeypatch.setattr(glfw, "set_key_callback", lambda window, callback: None)
    keys.attach()
    assert keys.offset_ms == 10.0
    for key in (glfw.KEY_RIGHT, glfw.KEY_RIGHT, glfw.KEY_UP, glfw.KEY_LEFT, glfw.KEY_A):
        keys(None, key, 0, glfw.PRESS, 0)
    keys(None, glfw.KEY_RIGHT, 0, glfw.RELEASE, 0)
    assert keys.offset_ms == 20.0 and not stopped

    keys(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
    assert keys.save and stopped == [1]
    keys(None, glfw.KEY_ESCAPE, 0, glfw.PRESS, 0)
    assert not keys.save


def test_the_offset_flag_reaches_the_plan(capsys) -> None:
    assert cli.main(["live", "projects.demo.demo_audio_file", "--av-offset-ms", "-20", "--dry-run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["av_offset_ms"] == -20.0
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["live", "x", "--av-offset-ms", "nan"])


def test_calibrate_without_a_sound_output_says_so(monkeypatch, capsys) -> None:
    monkeypatch.setattr(playback.sd, "query_devices", lambda **kwargs: (_ for _ in ()).throw(OSError("none")))
    assert cli.main(["calibrate", "--json"]) == 20
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "AUDIO_DEVICE_NOT_FOUND"
