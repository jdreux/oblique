from dataclasses import dataclass, field
from typing import List, Optional

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.fft_bands import FFTBands
from oblique.processing.spectral_centroid import SpectralCentroid

# Hardcoded shader array size - must match the shader declaration
SHADER_BANDS_SIZE = 512


@dataclass
class RyojiLinesParams(BaseAVParams):
    """Parameters for the RyojiLines module."""

    num_bands: ParamInt = param(SHADER_BANDS_SIZE, min=1, max=SHADER_BANDS_SIZE, doc="Number of FFT bands drawn.")
    fade_rate: ParamFloat = param(
        0.3, min=0.0, max=0.99, doc="Height, from the bottom of its cycle, at which a line starts to fade."
    )
    band_levels_processor: Optional[FFTBands] = field(
        default=None,
        metadata={
            "description": "FFT processor supplying band amplitudes, if not given to the module.",
        },
    )
    spectral_centroid_processor: Optional[SpectralCentroid] = field(
        default=None,
        metadata={
            "description": "Spectral centroid that sets the speed, if not given to the module.",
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
    description="Soft vertical columns of light, one per FFT band, with waves running down them.",
    tags=["minimal", "audio-reactive", "frequency-split", "rhythmic", "monochrome"],
    cost_hint="low",
    example=(
        "lines = RyojiLines(\n"
        "    RyojiLinesParams(width=width, height=height, num_bands=128),\n"
        "    FFTBands(audio, num_bands=512),\n"
        "    SpectralCentroid(audio),\n"
        ")"
    ),
    output="linear",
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
        band_levels_processor: Optional[FFTBands] = None,
        spectral_centroid_processor: Optional[SpectralCentroid] = None,
    ):
        super().__init__(params)
        # Initialize with zero bands - always use shader size
        # self.bands: List[float] = [0.0] * SHADER_BANDS_SIZE
        self.band_levels_processor = band_levels_processor or params.band_levels_processor
        self.spectral_centroid_processor = spectral_centroid_processor or params.spectral_centroid_processor
        if self.band_levels_processor is None or self.spectral_centroid_processor is None:
            raise ValueError("RyojiLines needs a band_levels_processor and a spectral_centroid_processor.")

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
            "u_resolution": self._resolve_resolution(),
            "u_bands": bands,  # Always 512 bands now
            "u_num_bands": min(self.value("num_bands"), SHADER_BANDS_SIZE),  # Use actual number of bands (up to 512)
            "u_spectral_brightness": spectral_brightness,
            # Same values as the shader's defaults
            "u_line_thickness": 0.01,
            "u_animation_speed": 0.05,
            "u_fade_rate": self.value("fade_rate"),
        }
        return uniforms
