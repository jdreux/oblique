from collections import deque
from typing import Any, Dict

import numpy as np

from oblique.core.paths import resolve_asset_path
from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput
from oblique.processing.base_processing_operator import HopOperator


class SpectralFlux(HopOperator[float]):
    """
    Computes the spectral flux (rate of change in the spectrum) of the audio signal.
    Returns a float >= 0: the distance between the spectrum of the last ``window`` samples and
    that of the ``window`` samples before them. The Hann window is scaled to a mean of 1, so
    magnitudes are those of an unwindowed spectrum.
    """

    metadata: Dict[str, Any] = {
        "name": "SpectralFlux",
        "description": "Computes the spectral flux (rate of change in the spectrum) of the audio signal.",
        "parameters": {},
    }

    def __init__(self, audio_input: AudioDeviceInput):
        super().__init__()
        self.audio_input = audio_input
        self.reset()

    def reset(self) -> None:
        self._spectra: deque[np.ndarray] = deque()
        self._flux = 0.0

    def value(self) -> float:
        return self._flux

    def step(self, window: np.ndarray, hop_time: float) -> None:
        mono = window.mean(axis=1)
        hann = np.hanning(len(mono))
        spectrum = np.abs(np.fft.rfft(mono * (hann / hann.mean())))
        self._spectra.append(spectrum)
        if len(self._spectra) > max(1, self.window // self.hop):
            previous = self._spectra.popleft()
            self._flux = float(np.sqrt(np.sum((spectrum - previous) ** 2)) / len(spectrum))


if __name__ == "__main__":  # pragma: no cover
    import sys

    from oblique.inputs.audio.core.audio_device_input import AudioDeviceInput

    file_path = (
        sys.argv[1]
        if len(sys.argv) > 1
        else str(resolve_asset_path("projects/demo/audio/Just takes one try mix even shorter [master]19.06.2025.wav"))
    )
    input_device = AudioDeviceInput(file_path, chunk_size=2048)
    input_device.start()
    op = SpectralFlux(input_device)
    for i in range(5):
        input_device.read()
        print(f"Chunk {i}: spectral flux = {op.process():.4f}")
    input_device.stop()
