"""A flash on the first frame that hears each click of ``test:click120``, and a bar timing it."""

import math
from pathlib import Path

from oblique import AudioFeatures, AudioFileInput, BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core.frame import current_frame
from oblique.inputs.audio.testsignals import ensure_test_audio


class ClickFlash(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_suffix(".frag"))

    def __init__(self, params: BaseAVParams, features: AudioFeatures) -> None:
        super().__init__(params)
        self.features = features

    def prepare_uniforms(self, t: float) -> dict:
        frame = current_frame()
        times = self.features.hat_times  # a click is all treble, so it counts as a hat
        age = frame.audio_time - times[-1] if times else math.inf
        # Heard since the previous frame: full. After that a dim tail.
        flash = 1.0 if age < frame.dt else 0.3 * math.exp(-age / 0.1)
        return {"u_flash": flash, "u_since": min(age / 0.5, 1.0) if times else 0.0}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    flash = ClickFlash(BaseAVParams(width=width, height=height), AudioFeatures(audio))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: flash)
