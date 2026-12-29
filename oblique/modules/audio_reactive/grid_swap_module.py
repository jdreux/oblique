from dataclasses import dataclass, field
from typing import Tuple

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, ParamTexture, Uniforms


@dataclass
class GridSwapModuleParams(BaseAVParams):
    swapped_texture: ParamTexture = field(
        metadata={
            "description": "Input texture whose grid cells are swapped.",
        }
    )
    grid_size: ParamInt = param(
        8, min=0, max=64, doc="Number of cells per axis in the swap grid. 0 passes the input through."
    )
    swap_frequency: ParamFloat = param(1.0, min=0.0, max=20.0, doc="Swap cadence in Hz.")
    swap_phase: ParamFloat = param(0.0, min=0.0, max=6.2832, doc="Phase offset applied to swap timing.")
    num_swaps: ParamInt = param(8, min=1, max=64, doc="Number of swap pairs applied each frame.")


class GridSwapModuleUniforms(Uniforms, total=True):
    u_time: float
    u_resolution: Tuple[int, int]
    u_grid_size: int
    u_swap_frequency: float
    u_swap_phase: float
    u_num_swaps: int
    u_tex0: moderngl.Texture


@oblique_module(
    category="audio_reactive",
    description="Cuts its input into a grid and swaps cells around on a timer.",
    tags=["geometric", "glitch", "rhythmic"],
    cost_hint="low",
    output="linear",
    example=("swapped = source.to(GridSwapModule, grid_size=8, swap_frequency=2.0)"),
)
class GridSwapModule(BaseAVModule[GridSwapModuleParams, GridSwapModuleUniforms]):
    """
    Grid Swap Module - Takes a texture input and performs square swapping operations on an NxN grid.
    Inspired by Ryoji Ikeda's geometric manipulations.
    """

    metadata = {
        "name": "GridSwapModule",
        "description": "Takes a texture input and performs square swapping operations on an NxN grid.",
        "parameters": GridSwapModuleParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/grid-swap-module.frag"
    passes_light = True

    def __init__(self, params: GridSwapModuleParams):
        """
        Initialize GridSwapModule module.
        Args:
            params (GridSwapModuleParams): Parameters for the module.
            module (BaseAVModule): Upstream module to get texture from.
        """
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> GridSwapModuleUniforms:
        """
        Return the uniforms needed for rendering.
        """
        uniforms: GridSwapModuleUniforms = {
            "u_time": t,
            "u_resolution": self._resolve_resolution(),
            "u_grid_size": self.value("grid_size"),
            "u_swap_frequency": self.value("swap_frequency"),
            "u_swap_phase": self.value("swap_phase"),
            "u_num_swaps": self.value("num_swaps"),
            "u_tex0": self.params.swapped_texture,
        }
        return uniforms
