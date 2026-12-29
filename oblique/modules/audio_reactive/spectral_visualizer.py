from dataclasses import dataclass
from typing import List, Optional

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamInt, Uniforms
from oblique.processing.fft_bands import FFTBands

SHADER_BANDS_SIZE = 512


@dataclass
class SpectralVisualizerParams(BaseAVParams):
    num_bands: ParamInt = param(
        SHADER_BANDS_SIZE, min=1, max=SHADER_BANDS_SIZE, doc="Number of FFT bins to visualize as vertical bars."
    )
    width: int = 800
    height: int = 600


class SpectralVisualizerUniforms(Uniforms, total=True):
    u_bands: List[float]
    u_num_bands: int


@oblique_module(
    category="audio_reactive",
    description="Dot-matrix FFT spectrum, coloured from cyan through white to orange by height.",
    tags=["audio-reactive", "frequency-split", "colorful", "rhythmic"],
    cost_hint="low",
    example=(
        "spectrum = SpectralVisualizerModule(\n"
        "    SpectralVisualizerParams(width=width, height=height), FFTBands(audio, num_bands=512)\n"
        ")"
    ),
    output="linear",
)
class SpectralVisualizerModule(BaseAVModule[SpectralVisualizerParams, SpectralVisualizerUniforms]):
    """
    SpectralVisualizer - Renders a frequency spectrum visualizer using FFT band data.
    Each column of dots is a frequency band, coloured by height.
    """

    metadata = {
        "name": "SpectralVisualizer",
        "description": "Renders a frequency spectrum visualizer with color mapping.",
        "parameters": SpectralVisualizerParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/spectral-visualizer.frag"

    def __init__(
        self,
        params: SpectralVisualizerParams = SpectralVisualizerParams(),
        band_levels_processor: Optional[FFTBands] = None,
    ):
        super().__init__(params)
        self.bands: List[float] = [0.0] * SHADER_BANDS_SIZE
        self.band_levels_processor = band_levels_processor

    def set_bands(self, bands: List[float]) -> None:
        if len(bands) < SHADER_BANDS_SIZE:
            self.bands = bands + [0.0] * (SHADER_BANDS_SIZE - len(bands))
        elif len(bands) > SHADER_BANDS_SIZE:
            self.bands = bands[:SHADER_BANDS_SIZE]
        else:
            self.bands = bands.copy()

    def prepare_uniforms(self, t: float) -> SpectralVisualizerUniforms:
        if self.band_levels_processor is not None:
            processor_bands = self.band_levels_processor.process()
            self.set_bands(list(processor_bands))
        uniforms: SpectralVisualizerUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_bands": self.bands,
            "u_num_bands": self.value("num_bands"),
        }
        return uniforms
