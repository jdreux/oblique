from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms


@dataclass
class BarrelDistortionParams(BaseAVParams):
    input_texture: ParamTexture = field(
        metadata={
            "description": "Input texture to apply radial distortion to.",
        }
    )
    strength: ParamFloat = param(
        0.1, min=-1.0, max=1.0, doc="Distortion strength (positive=barrel, negative=pincushion)."
    )
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.5, 0.5), min=0.0, max=1.0, doc="Normalized UV center point of distortion."
    )


class BarrelDistortionUniforms(Uniforms, total=True):
    u_strength: float
    u_center: tuple[float, float]
    u_texture: moderngl.Texture


@oblique_module(
    category="effects",
    description="Applies barrel or pincushion distortion to texture UV coordinates.",
    tags=["distortion", "transform", "geometric"],
    cost_hint="low",
    output="linear",
    example="source.to(BarrelDistortionModule, strength=0.2)",
)
class BarrelDistortionModule(BaseAVModule[BarrelDistortionParams, BarrelDistortionUniforms]):
    """
    Barrel/Pincushion distortion module that applies radial distortion to UV coordinates.
    Positive strength values create barrel distortion (bulging outward).
    Negative strength values create pincushion distortion (pinching inward).
    """

    metadata = {
        "name": "BarrelDistortionModule",
        "description": "Applies barrel or pincushion distortion to UV coordinates using radial transformation.",
        "parameters": {
            "input_texture": "ParamTexture",
            "strength": "float",
            "center": "tuple[float, float]",
        },
    }
    frag_shader_path: str = "modules/effects/shaders/barrel-distortion.frag"
    passes_light = True

    def __init__(self, params: BarrelDistortionParams):
        """
        Initialize Barrel Distortion module.

        Args:
            params (BarrelDistortionParams): Parameters for the distortion
        """
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> BarrelDistortionUniforms:
        """
        Return uniforms with distortion parameters.

        Args:
            t (float): Current time

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        uniforms: BarrelDistortionUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_strength": self.value("strength"),
            "u_center": self.value("center"),
            "u_texture": self.params.input_texture,
        }

        return uniforms
