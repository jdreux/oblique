from dataclasses import dataclass

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    TexturePass,
    Uniforms,
)


@dataclass
class ProtoplasmParams(BaseAVParams):
    """Parameters for the Protoplasm module."""


class ProtoplasmUniforms(Uniforms, total=True):
    u_time: float
    u_noise_texture: TexturePass


@oblique_module(
    category="experimental",
    description="Slow ray-marched organic forms. Fine detail changes with the frame size, and it is slow to draw.",
    tags=["experimental", "organic", "flowing", "chaotic", "evolving"],
    cost_hint="medium",
    example="ProtoplasmModule(ProtoplasmParams(width=width, height=height))",
)
class ProtoplasmModule(BaseAVModule[ProtoplasmParams, ProtoplasmUniforms]):
    """
    Protoplasm module that generates organic, volumetric patterns using ray marching and FBM noise.

    Features:
    - Organic, fluid-like volumetric patterns
    - Ray marched 3D space with procedural noise
    - GPU-accelerated pattern generation using GLSL
    - Based on a classic ShaderToy effect, adapted for Oblique
    """

    metadata = {
        "name": "ProtoplasmModule",
        "description": "Generates organic volumetric patterns using ray marching and FBM noise.",
        "parameters": ProtoplasmParams.__annotations__,
    }
    frag_shader_path = "modules/experimental/shaders/protoplasm.frag"

    noise_pass: TexturePass = TexturePass(
        frag_shader_path="modules/core/shaders/noise.frag",
    )

    def __init__(self, params: ProtoplasmParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> ProtoplasmUniforms:
        """
        Return uniforms for rendering.

        Args:
            t (float): Current time in seconds

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        return ProtoplasmUniforms(u_resolution=self._resolve_resolution(), u_time=t, u_noise_texture=self.noise_pass)
