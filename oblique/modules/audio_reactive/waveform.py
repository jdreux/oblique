"""The sound as a picture of numbers: one sample to a column, for other modules to read."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl
import numpy as np

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, Uniforms
from oblique.modules.core.units import frame_units
from oblique.processing.waveform import QUIET, Waveform


@dataclass
class WaveformParams(BaseAVParams):
    """Parameters of the waveform."""

    audio_input: BaseAudioInput = field(metadata={"description": "The sound, such as an AudioFileInput."})
    gain: ParamFloat = param(1.0, min=0.0, max=16.0, doc="Level of the samples.")
    even: ParamFloat = param(
        0.85, min=0.0, max=1.0, doc="How far quiet sounds are raised to loud ones. 0 is the bare samples, and flashes."
    )
    hold: ParamFloat = param(
        0.6, min=0.0, max=4.0, unit="s", doc="How long the last sound stands in a gap. Black between hits is a flash."
    )


class WaveformUniforms(Uniforms, total=True):
    u_samples: moderngl.Texture
    u_columns: int


@oblique_module(
    category="audio_reactive",
    description="The newest samples of the sound, one to a column: left channel above, right below. "
    "The lower half of the wave is darker than black, for BitsModule(signed=True) to read.",
    tags=["audio-reactive", "data", "precise", "monochrome"],
    cost_hint="low",
    output="linear",
    example="WaveformModule(WaveformParams(width=width, height=height, audio_input=audio)).to(BitsModule, signed=True)",
)
class WaveformModule(BaseAVModule[WaveformParams, WaveformUniforms]):
    """A steady tone stands still. The picture is as wide as the frame has units, also in a small frame."""

    metadata = {"name": "WaveformModule", "description": "Waveform.", "parameters": WaveformParams.__annotations__}
    frag_shader_path = "modules/audio_reactive/shaders/waveform.frag"
    texture_format = "rgba32f"  # a sample has more steps than a half float

    def __init__(self, params: WaveformParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "waveform"
        self.columns = min(frame_units(*self._resolve_resolution())[0], 8192)
        self.wave = Waveform(params.audio_input, self.columns)

    def render_texture(self, ctx, width, height, t, filter=moderngl.NEAREST):
        return super().render_texture(ctx, max(width, self.columns), height, t, moderngl.NEAREST)

    def prepare_uniforms(self, t: float) -> WaveformUniforms:
        self.wave.hold = max(self.value("hold"), 0.0)
        heard = self.wave.process()
        peak = max(float(np.abs(heard).max()), QUIET)
        row = np.zeros((self.columns, 4), dtype=np.float32)
        row[:, :2] = heard * self.value("gain") * peak ** -min(max(self.value("even"), 0.0), 1.0)
        samples = target_pool().acquire_persistent(self.uid, "samples", self.columns, 1, "rgba32f", moderngl.NEAREST)
        samples.texture.write(row.tobytes())
        return {
            "u_resolution": self._resolve_resolution(),
            "u_samples": samples.texture,
            "u_columns": self.columns,
        }
