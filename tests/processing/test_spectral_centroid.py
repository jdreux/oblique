import numpy as np
from fakes import FakeInput, whole

from oblique.processing import spectral_centroid as mod


def centroid(data):
    op = mod.SpectralCentroid(FakeInput(data))
    return whole(op, len(data)) if data is not None and len(data) else op


def test_spectral_centroid_basic() -> None:

    sr = 44100
    t = np.arange(sr // 100) / sr
    signal = np.sin(2 * np.pi * 4000 * t).astype(np.float32)
    op = centroid(signal)
    assert 0.0 < op.process() <= 1.0

    assert centroid(None).process() == 0.0
    assert centroid(np.array([])).process() == 0.0


def test_spectral_centroid_branches() -> None:

    sr = 44100
    t = np.arange(sr // 100) / sr

    def make(freq: float, stereo: bool = False) -> np.ndarray:
        sig = np.sin(2 * np.pi * freq * t).astype(np.float32)
        return np.stack([sig, sig], axis=1) if stereo else sig

    op = centroid(make(500, stereo=True))
    val = op.process()
    assert 0.0 <= val < 0.3

    op = centroid(make(3000))
    val = op.process()
    assert 0.3 <= val < 0.6

    op = centroid(make(6000))
    val = op.process()
    assert 0.6 <= val <= 1.0

    op = centroid(make(10000))
    assert op.process() > 0.0
