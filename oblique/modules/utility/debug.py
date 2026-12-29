from dataclasses import dataclass

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms


@dataclass
class DebugParams(BaseAVParams):
    number: ParamFloat = param(
        0.0, min=-1000000.0, max=1000000.0, doc="Numeric value exposed to the debug shader for inspection."
    )
    width: ParamInt = 800
    height: ParamInt = 600


class DebugUniforms(Uniforms, total=True):
    u_number: float


@oblique_module(
    category="utility",
    description="Test pattern: a grid of coloured squares that moves with number.",
    tags=["test-pattern", "colorful", "static"],
    cost_hint="low",
    example="DebugModule(DebugParams(width=width, height=height, number=t))",
)
class DebugModule(BaseAVModule[DebugParams, DebugUniforms]):
    """
    Debug module that displays an input number and string using a shader.
    """

    metadata = {
        "name": "DebugModule",
        "description": "Displays an input number and string for debugging purposes.",
        "parameters": {"number": float, "text": str},
    }
    frag_shader_path = "modules/utility/shaders/debug.frag"

    def prepare_uniforms(self, t: float) -> DebugUniforms:
        return DebugUniforms(u_number=self.value("number"), u_resolution=self._resolve_resolution())
