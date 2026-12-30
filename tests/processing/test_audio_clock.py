"""Analysis runs on the audio clock: the same values at every frame rate."""

import time
from contextlib import contextmanager

import numpy as np
import pytest
from fakes import FakeInput

from oblique.core.frame import FrameContext, begin_frame, end_frame
from oblique.inputs.audio import override
from oblique.inputs.audio.core import AudioFileInput
from oblique.processing.envelope import Envelope
from oblique.processing.fft_bands import FFTBands
from oblique.processing.normalized_amplitude import NormalizedAmplitudeOperator
from oblique.processing.spectral_centroid import SpectralCentroid
from oblique.processing.spectral_flux import SpectralFlux
from oblique.processing.zero_crossing_rate import ZeroCrossingRate

NAMES = ["fft", "amplitude", "centroid", "flux", "zcr", "envelope", "envelope_of_method", "envelope_of_envelope"]


@contextmanager
def frame_at(t: float, fps: float = 60.0):
    begin_frame(FrameContext(index=0, t=t, dt=1.0 / fps, fps=fps, audio_time=t, seed=0, mode="offline"))
    try:
        yield
    finally:
        end_frame()


def groove() -> AudioFileInput:
    with override("test:groove"):
        return AudioFileInput("unused.wav")


def operators(audio) -> dict:
    amplitude = NormalizedAmplitudeOperator(audio)
    envelope = Envelope(amplitude, decay=0.1)
    return {
        "fft": FFTBands(audio),
        "amplitude": amplitude,
        "centroid": SpectralCentroid(audio),
        "flux": SpectralFlux(audio),
        "zcr": ZeroCrossingRate(audio),
        "envelope": envelope,
        "envelope_of_method": Envelope(NormalizedAmplitudeOperator(audio).process, decay=0.1),
        "envelope_of_envelope": Envelope(envelope.process, decay=0.3),
    }


def run(times, sample_every: int = 1, only=NAMES) -> dict:
    """Values at every *sample_every*-th frame time, with the operators read in *only*."""
    audio = groove()
    ops = operators(audio)
    values: dict = {name: [] for name in only}
    for i, t in enumerate(times):
        audio.advance_to(t)
        with frame_at(t):
            for name in only:
                value = ops[name].process()
                if i % sample_every == 0:
                    values[name].append(value)
    return {name: np.array(rows) for name, rows in values.items()}


def assert_same(a: dict, b: dict, atol: float = 1e-9) -> None:
    for name in a:
        np.testing.assert_allclose(a[name], b[name], rtol=0, atol=atol, err_msg=name)


def test_values_do_not_depend_on_the_frame_rate() -> None:
    at_30 = run([i / 30 for i in range(300)])
    for fps in (60, 120):
        assert_same(at_30, run([i / fps for i in range(10 * fps)], sample_every=fps // 30))
    for name, values in at_30.items():
        assert np.ptp(values) > 0, f"{name} never moved"


def test_values_do_not_depend_on_how_frames_split_time() -> None:
    steady = run([i / 10 for i in range(60)])
    rng = np.random.default_rng(1)
    uneven, shared = [], []
    for i in range(60):
        shared.append(len(uneven))
        uneven += [i / 10, *np.sort(rng.uniform(i / 10, (i + 1) / 10, rng.integers(0, 5)))]
    jittered = run(uneven)
    assert_same(steady, {name: values[shared] for name, values in jittered.items()})


def test_an_envelope_read_late_or_alone_still_matches() -> None:
    """The source is heard from the start whether or not the envelope is its first reader."""
    alone = run([i / 30 for i in range(90)], only=["envelope"])
    both = run([i / 30 for i in range(90)], only=["amplitude", "envelope"])
    assert_same(alone, {"envelope": both["envelope"]})


@pytest.mark.parametrize("jump", [(5.0, 9.0), (9.0, 5.0)], ids=["gap", "backwards"])
def test_a_jump_starts_again_as_a_new_operator_would(jump) -> None:
    audio = groove()
    ops, values = operators(audio), []
    for t in jump:
        audio.advance_to(t)
        with frame_at(t):
            values = {name: op.process() for name, op in ops.items()}
    fresh = run([jump[1]])
    assert_same({name: values[name] for name in fresh}, {name: rows[0] for name, rows in fresh.items()})


class Spy(ZeroCrossingRate):
    def __init__(self, audio) -> None:
        super().__init__(audio)
        self.hops: list = []
        self.resets = 0

    def reset(self) -> None:
        super().reset()
        self.resets = getattr(self, "resets", -1) + 1

    def step(self, window, hop_time) -> None:
        self.hops.append((hop_time, window.copy()))


def test_hop_grid_windows_and_warm_up() -> None:
    ramp = np.arange(1, 44100 * 4 + 1, dtype=np.float32)
    audio = FakeInput(ramp)
    spy = Spy(audio)
    with frame_at(3.0):
        spy.process()
    times = np.array([t for t, _ in spy.hops])
    np.testing.assert_allclose(times * 44100 / 256, np.round(times * 44100 / 256))
    assert times[0] == pytest.approx(1.0, abs=256 / 44100) and times[-1] <= 3.0 < times[-1] + 256 / 44100
    for hop_time, window in (spy.hops[0], spy.hops[-1]):
        end = round(hop_time * 44100)
        np.testing.assert_array_equal(window[:, 0], ramp[end - 1024 : end])
    assert spy.resets == 1


def test_it_never_steps_past_the_audio_that_has_arrived() -> None:
    audio = FakeInput(np.ones(1000))
    spy = Spy(audio)
    with frame_at(1.0):
        spy.process()
    assert len(spy.hops) == 3
    np.testing.assert_array_equal(spy.hops[0][1][:768, 0], 0.0)  # before time zero
    with frame_at(1.1):
        spy.process()  # nothing new
    assert len(spy.hops) == 3
    audio.write(np.ones(100))  # the late block is analysed, with nothing missing
    with frame_at(1.2):
        spy.process()
    assert len(spy.hops) == 4 and spy.hops[-1][1].all()


def test_a_hop_that_fails_is_left_out_and_none_counts_twice() -> None:
    class Failing(Spy):
        failing = {5}

        def step(self, window, hop_time) -> None:
            super().step(window, hop_time)
            if round(hop_time * 44100 / 256) in self.failing:
                raise ValueError("no")

    spy = Failing(FakeInput(np.ones(44100)))
    envelope = Envelope(spy, decay=0.5)
    with frame_at(8 * 256 / 44100 + 1e-4):
        with pytest.raises(ValueError):
            envelope.process()
        envelope.process()  # another reader in the same frame
    with frame_at(12 * 256 / 44100 + 1e-4):
        envelope.process()
    assert [round(t * 44100 / 256) for t, _ in spy.hops] == list(range(1, 13))
    assert spy.resets == 1 and envelope._seen == 12


def test_outside_a_frame_it_runs_to_the_head() -> None:
    spy = Spy(FakeInput(np.ones(2560)))
    spy.process()
    assert len(spy.hops) == 10


@pytest.mark.parametrize("decay, expected", [(0.0, 0.0), (1.0, 1.0), (0.1, 1 - 0.9**30)])
@pytest.mark.parametrize("fps", [30, 120])
def test_a_plain_callable_is_held_over_the_time_between_frames(decay, expected, fps) -> None:
    envelope = Envelope(lambda: 1.0, decay=decay)
    for i in range(fps // 2):
        with frame_at((i + 1) / fps, fps):
            value = envelope.process()
    assert value == pytest.approx(expected)  # decay per 1/60 s, over half a second


@pytest.mark.parametrize("factor", [0.0, 1.0])
def test_fft_smoothing_factor_0_and_1_do_not_smooth(factor) -> None:
    audio = FakeInput(np.random.default_rng(0).uniform(-1, 1, 8192))
    bands = FFTBands(audio, smoothing_factor=factor)
    bands.process()
    audio.write(np.zeros(8192))
    assert bands.process() == [0.0] * 16


def _old_bands(bands: FFTBands, samples: np.ndarray) -> np.ndarray:
    """The maths of FFTBands before it moved to the audio clock, without its smoothing."""
    mag = np.abs(np.fft.rfft(samples[-bands.n_fft :] * np.hanning(bands.n_fft).astype(np.float32)))
    means = np.array([mag[b].mean() for b in bands.band_bins])
    return np.clip((20 * np.log10(np.maximum(means, 1e-9)) - bands.db_floor) * bands.scale, 0.0, 1.0)


@pytest.mark.parametrize("num_bands", [16, 64, 512])
def test_fft_bands_keep_their_scale_on_a_steady_tone(num_bands) -> None:
    tone = (0.5 * np.sin(2 * np.pi * 1000 * np.arange(44100) / 44100)).astype(np.float32)
    bands = FFTBands(FakeInput(tone), num_bands=num_bands)
    old = _old_bands(bands, tone)
    assert old.max() > 0.5
    # Far from the tone there is only rounding noise, which moves with the phase of the window.
    audible = old > 0
    np.testing.assert_allclose(np.array(bands.process())[audible], old[audible], atol=0.01)


@pytest.mark.parametrize("seconds", [2, 5, 8])
def test_centroid_follows_the_sweep_at_48_khz(seconds) -> None:
    rate = np.log(16_000 / 20) / 10
    t = np.arange(48_000 * 10) / 48_000
    sweep = 0.8 * np.sin(2 * np.pi * 20 * np.expm1(rate * t) / rate)
    centroid = SpectralCentroid(FakeInput(sweep[: 48_000 * seconds], sample_rate=48_000))
    centroid.process()
    assert centroid.centroid_hz == pytest.approx(20 * np.exp(rate * seconds), rel=0.1)


@pytest.mark.extended
def test_64_bands_cost_under_1_ms_a_frame() -> None:
    audio = groove()
    bands = FFTBands(audio, num_bands=64)
    batches = []
    for batch in range(5):
        start = time.process_time()
        for i in range(batch * 60, (batch + 1) * 60):
            audio.advance_to(i / 60)
            with frame_at(i / 60):
                bands.process()
        batches.append((time.process_time() - start) / 60)
    assert min(batches) < 1e-3, f"{min(batches) * 1e3:.2f} ms"


def test_a_live_device_is_followed_to_its_newest_sample() -> None:
    """A sound card's clock and the patch clock differ, so the head decides in a live loop."""
    audio = FakeInput(np.zeros(44100))
    audio.is_live = True
    audio.write(np.ones(4410))  # the head is at 1.1 s, all of the last window is loud
    operator = NormalizedAmplitudeOperator(audio)
    for mode, expected in (("offline", 0.0), ("live", 1.0)):
        begin_frame(FrameContext(index=0, t=1.0, dt=1 / 60, fps=60, audio_time=1.0, seed=0, mode=mode))
        try:
            assert operator.process() == pytest.approx(expected)
        finally:
            end_frame()
