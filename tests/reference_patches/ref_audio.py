"""An audio-reactive module on ``test:groove``."""

from oblique import AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.circle_echo import CircleEcho, CircleEchoParams
from oblique.processing.fft_bands import FFTBands


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    rings = CircleEcho(CircleEchoParams(width=width, height=height, n_circles=12), FFTBands(audio, num_bands=16))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: rings)
