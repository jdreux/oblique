from dataclasses import dataclass, field
from typing import Tuple

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, Uniforms
from oblique.processing.fft_bands import FFTBands


@dataclass
class CircleEchoParams(BaseAVParams):
    n_circles: int = field(
        default=8,
        metadata={
            "min": 1,
            "max": 16,
            "description": "Number of concentric circles to render.",
        },
    )
    mod_depth: float = field(
        default=0.8,
        metadata={
            "min": 0.0,
            "max": 1.0,
            "description": "Depth of radial modulation applied to each circle.",
        },
    )
    audio_level: float = field(
        default=0.0,
        metadata={
            "min": 0.0,
            "max": 1.0,
            "description": "Global audio reactivity gain for circle deformation.",
        },
    )


class CircleEchoUniforms(Uniforms, total=True):
    u_n_circles: int
    u_mod_depth: float
    u_audio_level: float
    u_band_amps: Tuple[float, ...]


@oblique_module(
    category="audio_reactive",
    description="Draws concentric circles whose modulation responds to audio bands.",
    tags=["geometric", "audio-reactive", "pulsing", "rhythmic"],
    cost_hint="medium",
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
            "u_resolution": (
                self._resolve_param(self.params.width),
                self._resolve_param(self.params.height),
            ),
            "u_n_circles": self._resolve_param(self.params.n_circles),
            "u_mod_depth": self._resolve_param(self.params.mod_depth),
            "u_audio_level": self._resolve_param(self.params.audio_level),
            "u_band_amps": tuple(self.band_levels_processor.process()),
        }
        return uniforms
