from dataclasses import dataclass

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, Uniforms


@dataclass
class IkedaTestPatternParams(BaseAVParams):
    """Parameters for the Ikeda Test Pattern module."""


class IkedaTestPatternUniforms(Uniforms, total=True):
    u_time: float


@oblique_module(
    category="audio_reactive",
    description="Flickering rows of black and white bars, in the manner of a data test pattern.",
    tags=["geometric", "minimal", "glitch", "monochrome"],
    cost_hint="low",
    example=("pattern = IkedaTestPatternModule(IkedaTestPatternParams(width=width, height=height))"),
    output="linear",
)
class IkedaTestPatternModule(BaseAVModule[IkedaTestPatternParams, IkedaTestPatternUniforms]):
    """Rows of black and white bars cut by noise, inspired by Ryoji Ikeda's test patterns."""

    metadata = {
        "name": "IkedaTestPatternModule",
        "description": "Generates geometric test patterns inspired by Ryoji Ikeda's visual style.",
        "parameters": IkedaTestPatternParams.__annotations__,
    }
    frag_shader_path = "modules/audio_reactive/shaders/ikeda-test-pattern.frag"

    def prepare_uniforms(self, t: float) -> IkedaTestPatternUniforms:
        return {"u_resolution": self._resolve_resolution(), "u_time": t}
