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
            "description": "Global amplitude scaling applied to mesh motion.",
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
    description="Renders a mesh-like spectrum shroud driven by FFT amplitudes.",
    tags=["audio-reactive", "flowing", "dense", "evolving"],
    cost_hint="high",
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
            "u_resolution": (self._resolve_param(self.params.width), self._resolve_param(self.params.height)),
            "u_fft_bands": self._resolve_param(self.params.fft_bands),
            "u_amp": self._resolve_param(self.params.amplitude),
        }
        return uniforms
