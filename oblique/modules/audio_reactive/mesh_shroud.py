from dataclasses import dataclass, field
from typing import Tuple

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamFloatList,
    Uniforms,
)


@dataclass
class MeshShroudParams(BaseAVParams):
    amplitude: ParamFloat = field(
        metadata={
            "min": 0.0,
            "max": 4.0,
            "description": "How far the lines move. 1 is normal, 0 lays them flat.",
        }
    )
    fft_bands: ParamFloatList = field(
        metadata={
            "description": "FFT amplitude array used by the mesh shroud shader.",
        }
    )


class MeshShroudUniforms(Uniforms, total=True):
    u_time: float
    u_resolution: Tuple[int, int]
    u_fft_bands: list[float]
    u_amp: float


@oblique_module(
    category="audio_reactive",
    description="Sixty-four fine white lines stacked into a rippling ribbon that follows FFT bands.",
    tags=["audio-reactive", "flowing", "dense", "evolving", "monochrome"],
    cost_hint="low",
    example=(
        "shroud = MeshShroudModule(\n"
        "    MeshShroudParams(width=width, height=height, amplitude=1.0, fft_bands=FFTBands(audio, num_bands=64))\n"
        ")"
    ),
    output="linear",
)
class MeshShroudModule(BaseAVModule[MeshShroudParams, MeshShroudUniforms]):
    """
    MeshShroudModule - Renders a floating mesh spectrum visualizer using FFT band data.
    """

    metadata = {
        "name": "MeshShroudModule",
        "description": "Renders a frequency spectrum visualizer with mesh animation.",
        "parameters": MeshShroudParams.__annotations__,
    }
    frag_shader_path = "modules/audio_reactive/shaders/mesh-shroud.frag"

    def __init__(
        self,
        params: MeshShroudParams,
    ):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> MeshShroudUniforms:
        uniforms: MeshShroudUniforms = {
            "u_time": t,
            "u_resolution": self._resolve_resolution(),
            "u_fft_bands": self._resolve_param(self.params.fft_bands),
            "u_amp": self.value("amplitude"),
        }
        return uniforms
