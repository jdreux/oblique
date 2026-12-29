from dataclasses import dataclass, field
from typing import List, Optional

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.fft_bands import FFTBands
from oblique.processing.spectral_centroid import SpectralCentroid

# Hardcoded shader array size - must match the shader declaration
SHADER_BANDS_SIZE = 512


@dataclass
class RyojiLinesParams(BaseAVParams):
    """Parameters for the RyojiLines module."""

    num_bands: ParamInt = field(
        default=SHADER_BANDS_SIZE,
        metadata={
            "min": 1,
            "max": SHADER_BANDS_SIZE,
            "description": "Number of FFT bands consumed by the shader.",
        },
    )
    fade_rate: ParamFloat = field(
        default=0.95,
        metadata={
            "min": 0.0,
            "max": 1.0,
            "description": "Trail fade factor used by the line animation.",
        },
    )
    band_levels_processor: Optional[FFTBands] = field(
        default=None,
        metadata={
            "description": "Optional FFT processor supplying band amplitudes.",
        },
    )
    spectral_centroid_processor: Optional[SpectralCentroid] = field(
        default=None,
        metadata={
            "description": "Optional spectral centroid processor for brightness modulation.",
        },
    )


class RyojiLinesUniforms(Uniforms, total=True):
    u_bands: List[float]
    u_num_bands: int
    u_spectral_brightness: float
    u_time: float
    u_line_thickness: float
    u_animation_speed: float
    u_fade_rate: float


@oblique_module(
    category="audio_reactive",
    description="Renders FFT-driven line fields with spectral brightness modulation.",
    tags=["geometric", "minimal", "audio-reactive", "frequency-split", "rhythmic"],
    cost_hint="medium",
)
class RyojiLines(BaseAVModule[RyojiLinesParams, RyojiLinesUniforms]):
    """
    RyojiLines - Renders animated parallel lines representing FFT frequency bands.
    Each line corresponds to a frequency band and animates based on the band's amplitude.
    Lines are arranged horizontally and animate vertically with varying intensity.
    """

    metadata = {
        "name": "RyojiLines",
        "description": "Renders animated parallel lines representing FFT frequency bands with vertical animation.",
        "parameters": RyojiLinesParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/ryoji-lines.frag"

    def __init__(
        self,
        params: RyojiLinesParams,
        band_levels_processor: FFTBands,
        spectral_centroid_processor: SpectralCentroid,
    ):
        super().__init__(params)
        # Initialize with zero bands - always use shader size
        # self.bands: List[float] = [0.0] * SHADER_BANDS_SIZE
        self.band_levels_processor = band_levels_processor
        self.spectral_centroid_processor = spectral_centroid_processor

    def prepare_uniforms(self, t: float) -> RyojiLinesUniforms:
        """
        Return the uniforms needed for rendering.
        """

        bands = list(self.band_levels_processor.process())
        if len(bands) < SHADER_BANDS_SIZE:
            # Pad with zeros to reach shader size
            bands = bands + [0.0] * (SHADER_BANDS_SIZE - len(bands))
        elif len(bands) > SHADER_BANDS_SIZE:
            # Truncate to shader size
            bands = bands[:SHADER_BANDS_SIZE]
        else:
            # Exact size
            bands = bands.copy()
        spectral_brightness = self.spectral_centroid_processor.process()

        uniforms: RyojiLinesUniforms = {
            "u_time": t,
            "u_resolution": (self._resolve_param(self.params.width), self._resolve_param(self.params.height)),
            "u_bands": bands,  # Always 512 bands now
            "u_num_bands": min(
                self._resolve_param(self.params.num_bands), SHADER_BANDS_SIZE
            ),  # Use actual number of bands (up to 512)
            "u_spectral_brightness": spectral_brightness,
            # Same values as the shader's defaults. ``params.fade_rate`` is not
            # wired up: its default differs, so using it would change the picture.
            "u_line_thickness": 0.01,
            "u_animation_speed": 0.05,
            "u_fade_rate": 0.3,
        }
        return uniforms
