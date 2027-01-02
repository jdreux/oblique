from typing import Any, List

import numpy as np
from typing_extensions import Dict

from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.timeline import sample_index
from oblique.processing.base_processing_operator import HopOperator, retention


class FFTBands(HopOperator[List[float]]):
    """
    Minimal, log‑spaced FFT band analyser for music visualisation.

    Parameters
    ----------
    audio_input : BaseAudioInput
        Audio to analyse. The sample rate comes from its timeline.
    n_fft       : int
        FFT size (power of two). 4096 gives ~10 Hz resolution at 44.1 kHz.
    num_bands     : int
        Number of logarithmic bands to return.
    f_min       : float
        Low‑cut in Hz.
    smoothing_factor : float
        Exponential moving average smoothing factor (0.0 to 1.0), per step at 60 steps a
        second: a time constant of ``-(1/60) / ln(1 - smoothing_factor)`` seconds, whatever
        the frame rate. Controls how much smoothing is applied to reduce jumpiness:
        - 0.0: No smoothing (very jumpy, immediate response)
        - 0.1: Heavy smoothing (very smooth, slow response)
        - 0.3: Moderate smoothing (balanced, default)
        - 0.5: Light smoothing (responsive but smooth)
        - 1.0: No smoothing (same as 0.0)
        Lower values = more smoothing, higher values = less smoothing.

    Bands are all zero until ``n_fft`` samples of audio exist.
    """

    metadata: Dict[str, Any] = {
        "name": "FFTBands",
        "description": "Extracts N logarithmically spaced frequency bands from the audio using FFT.",
        "parameters": {"num_bands": int, "sample_rate": int},
    }

    def __init__(
        self,
        audio_input: BaseAudioInput,
        n_fft: int = 4096,
        num_bands: int = 16,
        f_min: float = 20.0,
        smoothing_factor: float = 0.3,
    ) -> None:

        self.audio_input = audio_input
        self.sample_rate = audio_input.timeline.samplerate
        self.n_fft = n_fft
        self.n_bands = num_bands
        self.f_min = f_min
        self.f_max = self.sample_rate / 2
        self.window = n_fft
        self._hann = np.hanning(n_fft).astype(np.float32)

        # pre‑compute bin indices for each band
        freqs = np.fft.rfftfreq(n_fft, 1 / self.sample_rate)
        edges = np.logspace(np.log10(f_min), np.log10(self.f_max), num_bands + 1)

        # Calculate band bins and handle empty bands
        self.band_bins = []
        for i in range(num_bands):
            band_bins = np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0]
            if band_bins.size == 0:
                # If band is empty, find the closest frequency bin
                center_freq = np.sqrt(edges[i] * edges[i + 1])  # geometric mean
                closest_idx = np.argmin(np.abs(freqs - center_freq))
                band_bins = np.array([closest_idx])
            self.band_bins.append(band_bins)

        # dB scale parameters - a wide range, so that dense, loud music does not reach the top
        self.db_floor = -60.0  # silence → 0.0 (much lower floor)
        self.db_ceil = 60.0  # full‑scale sine → 1.0 (much lower ceiling)
        self.scale = 1.0 / (self.db_ceil - self.db_floor)

        # each band is a run of bins, so its mean comes from a running sum
        self._band_start = np.array([b[0] for b in self.band_bins])
        self._band_stop = np.array([b[-1] + 1 for b in self.band_bins])

        self._smoothing_factor = smoothing_factor  # 0.0 and 1.0 both mean no smoothing
        self.reset()

    # -------------------------------------------------------------

    def reset(self) -> None:
        self._smoothed_bands: np.ndarray | None = None

    def value(self) -> List[float]:
        """`n_bands` floats in [0..1]."""
        if self._smoothed_bands is None:
            return [0.0] * self.n_bands
        return self._smoothed_bands.tolist()

    def step(self, window: np.ndarray, hop_time: float) -> None:
        if sample_index(hop_time, self.sample_rate) < self.n_fft:
            return

        # windowed FFT of the mono mix
        mag = np.abs(np.fft.rfft(window.mean(axis=1) * self._hann))

        # average magnitude per band
        total = np.concatenate(([0.0], np.cumsum(mag)))
        bands = (total[self._band_stop] - total[self._band_start]) / (self._band_stop - self._band_start)

        # convert to dB (avoid log(0))
        bands = 20 * np.log10(np.maximum(bands, 1e-9))

        # map dB range to 0..1
        result = np.clip((bands - self.db_floor) * self.scale, 0.0, 1.0)

        # Apply smoothing
        if self._smoothed_bands is None:
            self._smoothed_bands = result
        else:
            keep = retention(self._smoothing_factor, self.hop / self.sample_rate) if self._smoothing_factor else 0.0
            self._smoothed_bands = (1.0 - keep) * result + keep * self._smoothed_bands
