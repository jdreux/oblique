import numpy as np
from fakes import FakeInput, whole

from oblique.processing import spectral_flux as mod


def test_spectral_flux_basic() -> None:
    audio = FakeInput(np.ones(8))
    op = whole(mod.SpectralFlux(audio), 8)
    assert op.process() == 0.0
    audio.write(np.zeros(8))
    assert op.process() > 0.0


def test_spectral_flux_edge_cases() -> None:
    assert mod.SpectralFlux(FakeInput()).process() == 0.0
    assert mod.SpectralFlux(FakeInput(np.array([]))).process() == 0.0

    audio = FakeInput(np.ones((8, 2)))
    op = whole(mod.SpectralFlux(audio), 8)
    op.process()
    audio.write(np.zeros((8, 2)))
    assert op.process() > 0.0
