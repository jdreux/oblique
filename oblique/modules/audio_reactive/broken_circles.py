"""
BrokenCirclesModule: Generates 5 concentric circles, each responding to a different input audio amplitude.
"""

from dataclasses import dataclass, field
from typing import List, Tuple

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, Uniforms
from oblique.processing.base_processing_operator import BaseProcessingOperator

# Metadata for the module
metadata = {
    "name": "BrokenCirclesModule",
    "description": "Generates 5 concentric circles that each respond to a different input audio amplitude.",
    "parameters": {
        "width": int,
        "height": int,
        "amplitudes": list,
    },
}


@dataclass(kw_only=True)
class BrokenCirclesParams(BaseAVParams):
    modulators: List[BaseProcessingOperator[float]] = field(
        metadata={
            "description": "List of five modulation operators, one per circle ring.",
        }
    )


class BrokenCirclesUniforms(Uniforms, total=True):
    u_resolution: Tuple[int, int]
    u_amplitudes: List[float]
    u_time: float


@oblique_module(
    category="audio_reactive",
    description="Five thick noise-shaded rings, each lit and sized by its own modulation operator.",
    tags=["geometric", "audio-reactive", "pulsing", "minimal"],
    cost_hint="low",
    example=(
        "rings = BrokenCirclesModule(\n"
        "    BrokenCirclesParams(width=width, height=height, modulators=[kick, bass, mid, hat, energy])\n"
        ")"
    ),
    output="linear",
)
class BrokenCirclesModule(BaseAVModule[BrokenCirclesParams, BrokenCirclesUniforms]):
    """
    AV module that draws 5 concentric circles, each modulated by a different audio amplitude.
    """

    metadata = {
        "name": "BrokenCirclesModule",
        "description": "Generates 5 concentric circles, each modulated by a different audio amplitude.",
        "parameters": BrokenCirclesParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/broken-circles.frag"

    def __init__(self, params: BrokenCirclesParams):
        assert len(params.modulators) == 5, "Expected 5 circles modulation operators"
        super().__init__(params)
        self.params = params

    def prepare_uniforms(self, t: float) -> BrokenCirclesUniforms:
        """
        Prepare parameters for the shader.
        Returns:
            Uniforms: Uniform values to pass to the shader.
        """
        amplitudes = [modulator.process() for modulator in self.params.modulators]
        return BrokenCirclesUniforms(
            u_resolution=self._resolve_resolution(),
            u_amplitudes=amplitudes,
            u_time=t,
        )
