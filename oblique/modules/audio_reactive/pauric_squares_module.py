from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamInt, ParamTexture, Uniforms


@dataclass
class PauricSquaresParams(BaseAVParams):
    """Parameters for the Pauric Squares module."""

    motif_texture: ParamTexture = field(
        metadata={
            "description": "Input motif texture sampled inside each tile cell.",
        }
    )
    tile_size: ParamInt = param(8, min=1, max=128, doc="Copies of the input per axis.")


class PauricSquaresUniforms(Uniforms, total=True):
    u_resolution: tuple[int, int]
    u_tile_size: int
    u_texture: moderngl.Texture


@oblique_module(
    category="audio_reactive",
    description="Repeats its input in a grid of small squares.",
    tags=["geometric", "minimal", "dense"],
    cost_hint="low",
    output="linear",
    example=("tiled = source.to(PauricSquaresModule, tile_size=8)"),
)
class PauricSquaresModule(BaseAVModule[PauricSquaresParams, PauricSquaresUniforms]):
    """
    Repeats the input in a grid of squares, after Pauric Freeman.
    """

    metadata = {
        "name": "PauricSquaresModule",
        "description": "Repeats the input in a grid of squares.",
        "parameters": PauricSquaresParams.__annotations__,
    }
    frag_shader_path = "modules/audio_reactive/shaders/pauric-squares.frag"
    passes_light = True

    def __init__(self, params: PauricSquaresParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> PauricSquaresUniforms:
        """
        Return uniforms for rendering.

        Args:
            t (float): Current time in seconds

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        return PauricSquaresUniforms(
            u_resolution=self._resolve_resolution(),
            u_tile_size=self.value("tile_size"),
            u_texture=self.params.motif_texture,
        )
