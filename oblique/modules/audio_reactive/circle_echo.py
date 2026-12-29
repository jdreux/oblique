from dataclasses import dataclass
from typing import Tuple

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.fft_bands import FFTBands


@dataclass
class CircleEchoParams(BaseAVParams):
    n_circles: ParamInt = param(8, min=1, max=16, doc="Number of concentric circles to render.")
    mod_depth: ParamFloat = param(0.8, min=0.0, max=1.0, doc="Depth of radial modulation applied to each circle.")
    audio_level: ParamFloat = param(
        0.0, min=0.0, max=1.0, doc="Extra deformation on top: 1 doubles it. Drive it from loudness."
    )


class CircleEchoUniforms(Uniforms, total=True):
    u_n_circles: int
    u_mod_depth: float
    u_audio_level: float
    u_band_amps: Tuple[float, ...]


@oblique_module(
    category="audio_reactive",
    description="Thin concentric rings with echoes, deformed by FFT bands.",
    tags=["geometric", "audio-reactive", "pulsing", "rhythmic"],
    cost_hint="low",
    example=(
        "rings = CircleEcho(CircleEchoParams(width=width, height=height, n_circles=12), FFTBands(audio, num_bands=16))"
    ),
    output="linear",
)
class CircleEcho(BaseAVModule[CircleEchoParams, CircleEchoUniforms]):
    """
    CircleEcho - Concentric modulated circles.
    """

    metadata = {
        "name": "CircleEcho",
        "description": "Concentric modulated circles.",
        "parameters": CircleEchoParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/circle-echo.frag"

    def __init__(self, params: CircleEchoParams, band_levels_processor: FFTBands):
        """
        Initialize CircleEcho module.
        Args:
            params (CircleEchoParams): Parameters for the module.
            band_levels_processor (Optional[FFTBands]): Optional processor for band amplitudes.
        """
        super().__init__(params)
        self.band_levels_processor = band_levels_processor

    def prepare_uniforms(self, t: float) -> CircleEchoUniforms:
        uniforms: CircleEchoUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_n_circles": self.value("n_circles"),
            "u_mod_depth": self.value("mod_depth"),
            "u_audio_level": self.value("audio_level"),
            "u_band_amps": tuple(self.band_levels_processor.process()),
        }
        return uniforms
