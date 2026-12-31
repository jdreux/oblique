from dataclasses import dataclass

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, Uniforms


@dataclass
class NoiseBarsParams(BaseAVParams):
    """Parameters for the Noise Bars module."""


class NoiseBarsUniforms(Uniforms, total=True):
    u_time: float


@oblique_module(
    category="audio_reactive",
    description="Rows of black and white bars that open, close and join at random.",
    tags=["geometric", "minimal", "fragmented", "monochrome"],
    cost_hint="low",
    example=("pattern = NoiseBarsModule(NoiseBarsParams(width=width, height=height))"),
    output="linear",
)
class NoiseBarsModule(BaseAVModule[NoiseBarsParams, NoiseBarsUniforms]):
    """Rows of black and white bars whose edges wander at random."""

    metadata = {
        "name": "NoiseBarsModule",
        "description": "Rows of black and white bars that open, close and join at random.",
        "parameters": NoiseBarsParams.__annotations__,
    }
    frag_shader_path = "modules/audio_reactive/shaders/noise-bars.frag"

    def prepare_uniforms(self, t: float) -> NoiseBarsUniforms:
        return {"u_resolution": self._resolve_resolution(), "u_time": t}
