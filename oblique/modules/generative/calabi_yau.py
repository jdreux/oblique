from dataclasses import dataclass

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, Uniforms


@dataclass
class CalabiYauParams(BaseAVParams):
    speed: ParamFloat = param(0.6, min=0.0, max=3.0, doc="Rotation speed.")
    n_folds: ParamFloat = param(5.0, min=3.0, max=8.0, doc="Number of CY lobes.")
    scale: ParamFloat = param(0.4, min=0.1, max=1.0, doc="Surface radius.")
    fold_depth: ParamFloat = param(0.22, min=0.0, max=0.4, doc="Depth of surface folds.")
    amplitude: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Audio amplitude.")
    bass: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Low-frequency energy.")
    centroid: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Spectral centroid.")


class CalabiYauUniforms(Uniforms, total=True):
    u_time: float
    u_speed: float
    u_n_folds: float
    u_scale: float
    u_fold_depth: float
    u_amplitude: float
    u_bass: float
    u_centroid: float


@oblique_module(
    category="generative",
    description="Turning wireframe of a lobed Calabi-Yau-like surface; amplitude, bass and centroid drive it.",
    tags=["geometric", "3d", "raymarching", "wireframe", "audio-reactive", "organic"],
    cost_hint="low",
    output="linear",
    example="CalabiYau(CalabiYauParams(width=width, height=height, scale=0.6)).finish()",
)
class CalabiYau(BaseAVModule[CalabiYauParams, CalabiYauUniforms]):
    metadata = {
        "name": "CalabiYau",
        "description": "Raymarched Calabi-Yau manifold cross-section.",
        "parameters": CalabiYauParams.__annotations__,
    }
    frag_shader_path: str = "modules/generative/shaders/calabi_yau.frag"

    def __init__(self, params: CalabiYauParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> CalabiYauUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_time": t,
            "u_speed": self.value("speed"),
            "u_n_folds": self.value("n_folds"),
            "u_scale": self.value("scale"),
            "u_fold_depth": self.value("fold_depth"),
            "u_amplitude": self.value("amplitude"),
            "u_bass": self.value("bass"),
            "u_centroid": self.value("centroid"),
        }
