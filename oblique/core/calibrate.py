"""``oblique calibrate``: a click twice a second and a flash on each, lined up by eye and ear.

It runs the engine and playback that patches use, so the offset found holds for them.
"""

from __future__ import annotations

from dataclasses import dataclass

import glfw  # type: ignore
import numpy as np

from oblique.core.av_config import store_offset_ms
from oblique.core.errors import ObliqueError
from oblique.core.frame import current_frame
from oblique.core.logger import info
from oblique.core.oblique_engine import ObliqueEngine
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.playback import output_device_name
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.inputs.audio.timeline import ArrayTimeline
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams
from oblique.processing.audio_features import AudioFeatures
from oblique.toolkit.results import Result

STEP_MS = 5.0
_REPEATS = 30  # of the 10 s click track: 5 minutes
_FLASH_SECONDS = 0.1
_KEY_STEPS = {glfw.KEY_LEFT: -STEP_MS, glfw.KEY_DOWN: -STEP_MS, glfw.KEY_RIGHT: STEP_MS, glfw.KEY_UP: STEP_MS}


@dataclass
class CalibrationResult(Result):
    device: str
    av_offset_ms: float
    saved: str | None  # the file written, None if quit without saving

    def summary(self) -> str:
        outcome = f"saved to {self.saved}" if self.saved else "not saved"
        return f"Offset for '{self.device}': {self.av_offset_ms:+g} ms, {outcome}."


class ClickFlash(BaseAVModule):
    """White for 0.1 s from the moment each click is heard: two flashes a second."""

    frag_shader_path = "shaders/flash.frag"

    def __init__(self, params: BaseAVParams, features: AudioFeatures) -> None:
        super().__init__(params)
        self.features = features

    def prepare_uniforms(self, t: float) -> dict:
        clicks = self.features.hat_times  # a click is all treble, so it counts as a hat
        lit = bool(clicks) and current_frame().audio_time - clicks[-1] < _FLASH_SECONDS
        return {"u_flash": 1.0 if lit else 0.0}


def click_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("click120")))
    track = audio.source.timeline
    audio.source.timeline = ArrayTimeline(np.tile(track.data, (_REPEATS, 1)), track.samplerate)
    flash = ClickFlash(BaseAVParams(width=width, height=height), AudioFeatures(audio))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: flash)


class _Keys:
    """The arrows move the offset the picture uses, Enter keeps it, Esc does not."""

    def __init__(self, engine: ObliqueEngine) -> None:
        self.engine = engine
        self.offset_ms = 0.0
        self.save = False

    def attach(self) -> None:
        """Start reading keys, once the engine has its window and has loaded the stored offset."""
        glfw.set_key_callback(self.engine.window, self)
        info("Right or Up if the flash comes after the click, Left or Down if it comes before.")
        self._show()

    def __call__(self, window, key: int, scancode: int, action: int, mods: int) -> None:
        if action == glfw.RELEASE:
            return
        if key in _KEY_STEPS:
            self.engine.runner.av_offset += _KEY_STEPS[key] / 1000.0
            self._show()
        elif key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER, glfw.KEY_ESCAPE):
            self.save = key != glfw.KEY_ESCAPE
            self.engine.stop()

    def _show(self) -> None:
        self.offset_ms = round(self.engine.runner.av_offset * 1000.0, 3)
        text = f"Offset {self.offset_ms:+g} ms"
        glfw.set_window_title(self.engine.window, f"{text} | arrows: 5 ms, Enter: save, Esc: quit")
        info(text)


def run_calibration(monitor: int | None = None) -> CalibrationResult:
    """Open the window and run until Enter, Esc or the window closes. Only Enter stores."""
    device = output_device_name()
    if device is None:
        raise ObliqueError(
            "AUDIO_DEVICE_NOT_FOUND", "There is no sound output to calibrate.", "Run 'oblique list-devices'."
        )
    engine = ObliqueEngine(click_patch(800, 600), title="Oblique calibrate", monitor=monitor)
    keys = _Keys(engine)
    attached = False

    def before_frame() -> None:
        nonlocal attached
        if not attached:
            keys.attach()
            attached = True

    engine.run(before_frame)
    saved = str(store_offset_ms(device, keys.offset_ms)) if keys.save else None
    return CalibrationResult(device, keys.offset_ms, saved)
