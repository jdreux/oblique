import numpy as np

from oblique.processing import spectral_flux as mod


class DummyAudio:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def peek(self):  # pragma: no cover - interface placeholder
        return self.chunks.pop(0) if self.chunks else None


def test_spectral_flux_basic() -> None:
    audio = DummyAudio([np.ones(8), np.zeros(8)])
    op = mod.SpectralFlux(audio)
    assert op.process() == 0.0
    assert op.process() > 0.0


def test_spectral_flux_edge_cases() -> None:
    assert mod.SpectralFlux(DummyAudio([None])).process() == 0.0
    assert mod.SpectralFlux(DummyAudio([np.array([])])).process() == 0.0

    audio = DummyAudio([np.ones((8, 2)), np.zeros((8, 2))])
    op = mod.SpectralFlux(audio)
    op.process()
    assert op.process() > 0.0
