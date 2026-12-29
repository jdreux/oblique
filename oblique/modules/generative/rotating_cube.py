from dataclasses import dataclass

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, Uniforms


@dataclass
class RotatingCubeParams(BaseAVParams):
    speed: ParamFloat = param(1.0, min=0.0, max=5.0, doc="Rotation speed multiplier.")
    edge_width: ParamFloat = param(2.0, min=0.5, max=8.0, doc="Width of the edges, in pixels of a 900 px high frame.")
    cube_size: ParamFloat = param(0.2, min=0.1, max=0.8, doc="Size of the cube relative to the viewport.")
    amplitude: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Overall audio amplitude (RMS).")
    bass: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Low-frequency energy for bass-driven effects.")
    centroid: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Spectral centroid for color temperature.")
    explode: ParamFloat = param(0.0, min=0.0, max=1.0, doc="How far amplitude pushes the corners out.")


class RotatingCubeUniforms(Uniforms, total=True):
    u_time: float
    u_speed: float
    u_edge_width: float
    u_cube_size: float
    u_amplitude: float
    u_bass: float
    u_centroid: float
    u_explode: float


@oblique_module(
    category="generative",
    description="Wireframe tesseract (4D cube) turning. Bass grows it, amplitude adds glow, centroid warms the glow.",
    tags=["geometric", "wireframe", "3d", "audio-reactive", "minimal"],
    cost_hint="low",
    output="linear",
    example="RotatingCube(RotatingCubeParams(width=width, height=height, cube_size=0.4)).finish()",
)
class RotatingCube(BaseAVModule[RotatingCubeParams, RotatingCubeUniforms]):
    metadata = {
        "name": "RotatingCube",
        "description": "Wireframe rotating cube with audio-reactive modulation.",
        "parameters": RotatingCubeParams.__annotations__,
    }
    frag_shader_path: str = "modules/generative/shaders/rotating_cube.frag"

    def __init__(self, params: RotatingCubeParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> RotatingCubeUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_time": t,
            "u_speed": self.value("speed"),
            "u_edge_width": self.value("edge_width"),
            "u_cube_size": self.value("cube_size"),
            "u_amplitude": self.value("amplitude"),
            "u_bass": self.value("bass"),
            "u_centroid": self.value("centroid"),
            "u_explode": self.value("explode"),
        }
