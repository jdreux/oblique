from dataclasses import dataclass, field
from typing import Tuple

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, ParamTexture, Uniforms

_OVER_SHADER = "modules/effects/shaders/polka-dots-over.frag"


@dataclass
class PolkaDotsParams(BaseAVParams):
    input_texture: ParamTexture = field(
        default=None,
        metadata={
            "description": "Optional picture to draw the dots over.",
        },
    )
    grid_cols: ParamInt = param(12, min=2, max=64, doc="Number of dot columns.")
    grid_rows: ParamInt = param(8, min=2, max=64, doc="Number of dot rows.")
    dot_radius: ParamFloat = param(0.35, min=0.05, max=0.5, doc="Dot radius relative to cell size.")
    hue_shift: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Rotate the entire color palette.")
    saturation: ParamFloat = param(1.0, min=0.0, max=2.0, doc="Saturation multiplier for dot colors.")
    brightness: ParamFloat = param(1.0, min=0.0, max=2.0, doc="Brightness multiplier for dot colors.")
    edge_softness: ParamFloat = param(0.02, min=0.0, max=0.2, doc="Anti-aliasing softness at dot edges.")


class PolkaDotsUniforms(Uniforms, total=True):
    u_resolution: Tuple[int, int]
    u_grid_cols: int
    u_grid_rows: int
    u_dot_radius: float
    u_hue_shift: float
    u_saturation: float
    u_brightness: float
    u_edge_softness: float


@oblique_module(
    category="effects",
    description="A grid of polka dots in 55 colours, on a transparent background or over the input.",
    tags=["geometric", "pattern", "colorful", "overlay"],
    cost_hint="low",
    example="PolkaDotsModule(PolkaDotsParams(width=width, height=height, grid_cols=16, grid_rows=9))",
)
class PolkaDotsModule(BaseAVModule[PolkaDotsParams, PolkaDotsUniforms]):
    metadata = {
        "name": "PolkaDotsModule",
        "description": "Colorful polka dots on transparent background.",
        "parameters": PolkaDotsParams.__annotations__,
    }
    frag_shader_path: str = "modules/effects/shaders/polka-dots.frag"

    def __init__(self, params: PolkaDotsParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> PolkaDotsUniforms:
        uniforms: PolkaDotsUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_grid_cols": self.value("grid_cols"),
            "u_grid_rows": self.value("grid_rows"),
            "u_dot_radius": self.value("dot_radius"),
            "u_hue_shift": self.value("hue_shift"),
            "u_saturation": self.value("saturation"),
            "u_brightness": self.value("brightness"),
            "u_edge_softness": self.value("edge_softness"),
        }
        if self.params.input_texture is not None:
            uniforms["u_input_texture"] = self.params.input_texture
            self.texture_pass.frag_shader_path = _OVER_SHADER
        else:
            self.texture_pass.frag_shader_path = self.frag_shader_path
        return uniforms
