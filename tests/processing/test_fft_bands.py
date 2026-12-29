import numpy as np
from fakes import FakeInput

from oblique.processing import fft_bands as mod


def test_fft_bands_basic() -> None:

    audio = FakeInput(sample_rate=48000, channels=2)
    fft = mod.FFTBands(audio, n_fft=8, num_bands=4, smoothing_factor=0.5)
    fft.hop = 4

    assert fft.process() == [0.0] * 4  # no audio
    audio.write(np.ones((4, 2)))
    assert fft.process() == [0.0] * 4  # still filling buffer
    audio.write(np.ones(10))
    res = fft.process()
    assert len(res) == 4 and all(0.0 <= v <= 1.0 for v in res) and any(res)
    audio.write(np.ones(8) * 2)
    res2 = fft.process()
    assert len(res2) == 4 and all(0.0 <= v <= 1.0 for v in res2) and res2 != res


def test_fft_bands_missing_audio() -> None:

    fft = mod.FFTBands(FakeInput(sample_rate=48000), n_fft=8, num_bands=2)
    assert fft.process() == [0.0, 0.0]
