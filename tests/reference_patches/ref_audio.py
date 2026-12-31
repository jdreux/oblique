"""An audio-reactive module on ``test:groove``."""

from oblique import AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.processing.fft_bands import FFTBands


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    params = SpectralVisualizerParams(width=width, height=height, num_bands=64)
    spectrum = SpectralVisualizerModule(params, FFTBands(audio, num_bands=64))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: spectrum)
