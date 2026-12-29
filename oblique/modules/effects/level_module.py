from dataclasses import dataclass, field
from typing import Tuple

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamBool, ParamFloat, Uniforms


@dataclass(kw_only=True)
class LevelParams(BaseAVParams):
    """
    Parameters for the Level module.

    Attributes:
        parent_module (BaseAVModule): Parent module providing the input texture.
        invert (bool): Invert colors (black↔white, red↔cyan, etc.)
        black_level (float): Clamp pixels with luminance <= this value to black (0.0-1.0)
        brightness (float): Add/subtract offset to RGB channels (-1.0 to 1.0)
        gamma (float): Gamma correction for non-linear brightness adjustment (0.1-3.0 typical)
        contrast (float): Scale factor for RGB channels around mid-gray (0.5-2.0 typical)
        opacity (float): Alpha channel adjustment (0.0-1.0)
    """

    parent_module: BaseAVModule = field(
        metadata={
            "description": "Source module whose output texture is level-adjusted.",
        }
    )
    # Pre-processing operations
    invert: ParamBool = param(False, min=0, max=1, doc="Invert the colours, after the other adjustments.")
    black_level: ParamFloat = param(
        0.0, min=0.0, max=1.0, doc="Luminance threshold below which pixels are clamped to black."
    )
    brightness: ParamFloat = param(0.0, min=-1.0, max=1.0, doc="Linear RGB offset added after contrast.")
    gamma: ParamFloat = param(1.0, min=0.1, max=4.0, doc="Gamma correction factor (1.0 leaves gamma unchanged).")
    contrast: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Contrast multiplier around mid-gray.")

    # Post-processing
    opacity: ParamFloat = param(1.0, min=0.0, max=1.0, doc="Final alpha multiplier.")


class LevelUniforms(Uniforms, total=True):
    """Uniforms for the Level module shader."""

    u_resolution: Tuple[int, int]
    u_texture: moderngl.Texture
    u_invert: float  # 1.0 if invert enabled, 0.0 otherwise
    u_black_level: float
    u_brightness: float
    u_gamma: float
    u_contrast: float
    u_opacity: float


@oblique_module(
    category="effects",
    description="Black level, contrast, brightness, gamma, invert and opacity. Light above 1 is kept.",
    tags=["clean", "composite", "transform"],
    cost_hint="low",
    output="linear",
    example="source.to(LevelModule, contrast=1.4, black_level=0.02)",
)
class LevelModule(BaseAVModule[LevelParams, LevelUniforms]):
    """
    Level module that applies level adjustments to input textures.

    This module implements:
    - Brightness adjustment (add/subtract offset)
    - Contrast adjustment (scale factor around mid-gray)
    - Gamma correction (non-linear brightness)
    - Color inversion (black↔white, red↔cyan, etc.)
    - Black level clamping (luminance-based)
    - Opacity adjustment

    Takes a parent module as input and applies level operations in real-time.
    All operations are performed in a single GPU pass for optimal performance.
    """

    metadata = {
        "name": "LevelModule",
        "description": "Applies level adjustments (brightness, contrast, gamma, invert, black level, opacity) "
        "to input textures.",
        "parameters": {
            "invert": "bool",
            "black_level": "float",
            "brightness": "float",
            "gamma": "float",
            "contrast": "float",
            "opacity": "float",
        },
    }
    frag_shader_path: str = "modules/effects/shaders/level-module.frag"
    passes_light = True

    def __init__(self, params: LevelParams):
        """
        Initialize Level module.

        Args:
            params (LevelParams): Parameters for the level adjustments
            parent_module (BaseAVModule): Parent module to apply level adjustments to
        """
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> LevelUniforms:
        """
        Return uniforms for level adjustments.

        Args:
            t (float): Current time

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        uniforms: LevelUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_texture": self.params.parent_module,
            "u_invert": 1.0 if self.value("invert") else 0.0,
            "u_black_level": self.value("black_level"),
            "u_brightness": self.value("brightness"),
            "u_gamma": self.value("gamma"),
            "u_contrast": self.value("contrast"),
            "u_opacity": self.value("opacity"),
        }

        return uniforms
