from typing import Any, Dict

import numpy as np

from oblique.core.paths import resolve_asset_path
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.processing.base_processing_operator import HopOperator


class SpectralCentroid(HopOperator[float]):
    """
    Computes the spectral centroid (brightness) of the audio signal.
    Returns a float in [0, 1] humanized for techno music. ``centroid_hz`` holds the same
    centroid in Hz. Each is taken over the last ``window`` samples, under a Hann window.
    """

    metadata: Dict[str, Any] = {
        "name": "SpectralCentroid",
        "description": "Computes the spectral centroid (brightness) of the audio signal, humanized for techno music.",
        "parameters": {},
    }

    def __init__(self, audio_input: BaseAudioInput):
        super().__init__()
        self.audio_input = audio_input
        # Techno music typically has meaningful brightness content up to ~8kHz
        # We'll use this as our "bright" reference instead of Nyquist
        self.bright_freq_threshold = 8000.0  # Hz
        self.sample_rate = float(audio_input.timeline.samplerate)
        self.reset()

    def reset(self) -> None:
        self.centroid_hz = 0.0
        self._humanized = 0.0

    def value(self) -> float:
        return self._humanized

    def step(self, window: np.ndarray, hop_time: float) -> None:
        mono = window.mean(axis=1)
        spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
        freqs = np.fft.rfftfreq(len(mono), d=1.0 / self.sample_rate)

        # Calculate raw centroid
        total = np.sum(spectrum)
        centroid = self.centroid_hz = float(np.sum(freqs * spectrum) / total) if total > 0 else 0.0

        # Humanize the centroid for techno music:
        # 1. Normalize by our "bright" threshold instead of Nyquist
        # 2. Apply a non-linear curve that emphasizes the musically relevant range
        # 3. Clamp to [0, 1] with a curve that makes "bright" techno closer to 1

        # Normalize by bright threshold (8kHz for techno)
        norm_centroid = centroid / self.bright_freq_threshold

        # Apply non-linear mapping to emphasize musically relevant brightness
        # This curve makes:
        # - 0-2kHz (bass/kick range): maps to 0-0.3
        # - 2-4kHz (mid range): maps to 0.3-0.6
        # - 4-8kHz (bright range): maps to 0.6-1.0
        # - >8kHz: saturates towards 1.0

        if norm_centroid <= 0.25:  # 0-2kHz range
            humanized = norm_centroid * 1.2  # Gentle slope for bass
        elif norm_centroid <= 0.5:  # 2-4kHz range
            humanized = 0.3 + (norm_centroid - 0.25) * 1.2  # Steeper for mids
        elif norm_centroid <= 1.0:  # 4-8kHz range
            humanized = 0.6 + (norm_centroid - 0.5) * 0.8  # Steep for bright
        else:  # >8kHz
            humanized = 1.0 - np.exp(-(norm_centroid - 1.0) * 0.5)  # Saturate

        # Ensure we stay in [0, 1] range
        humanized = np.clip(humanized, 0.0, 1.0)

        self._humanized = float(humanized)


if __name__ == "__main__":  # pragma: no cover
    import sys

    from oblique.inputs.audio.core.audio_file_input import AudioFileInput

    file_path = (
        sys.argv[1]
        if len(sys.argv) > 1
        else str(resolve_asset_path("projects/demo/audio/Just takes one try mix even shorter [master]19.06.2025.wav"))
    )
    input_device = AudioFileInput(file_path, chunk_size=2048)
    input_device.start()
    op = SpectralCentroid(input_device)
    for i in range(5):
        input_device.read()
        print(f"Chunk {i}: spectral centroid = {op.process():.4f}")
    input_device.stop()
