from dataclasses import dataclass, field
from typing import Tuple

import moderngl
import numpy as np

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms


@dataclass
class TransformParams(BaseAVParams):
    input_texture: ParamTexture = field(
        metadata={
            "description": "Input texture to transform in UV space.",
        }
    )
    scale: tuple[ParamFloat, ParamFloat] = field(
        default=(1.0, 1.0),
        metadata={
            "min": 0.0,
            "max": 8.0,
            "description": "X/Y scale multipliers applied in the transform matrix.",
        },
    )
    angle: ParamFloat = field(
        default=0.0,
        metadata={
            "min": -360.0,
            "max": 360.0,
            "description": "Rotation angle in degrees.",
        },
    )
    pivot: tuple[ParamFloat, ParamFloat] = field(
        default=(0.5, 0.5),
        metadata={
            "min": 0.0,
            "max": 1.0,
            "description": "Normalized pivot point used for scaling and rotation.",
        },
    )
    translate: tuple[ParamFloat, ParamFloat] = field(
        default=(0.0, 0.0),
        metadata={
            "min": -1.0,
            "max": 1.0,
            "description": "Normalized UV translation offset (x, y).",
        },
    )
    transform_order: str = field(
        default="SRT",
        metadata={
            "description": "Order of affine operations (permutation of S, R, T).",
            "enum_values": ["SRT", "STR", "RST", "RTS", "TSR", "TRS"],
        },
    )


class TransformUniforms(Uniforms, total=True):
    u_transform_matrix: Tuple[
        Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]
    ]  # 3x3 matrix as mat3
    u_texture: moderngl.Texture


@oblique_module(
    category="utility",
    description="Applies affine UV transformations using a configurable mat3 pipeline.",
    tags=["transform", "clean", "static"],
    cost_hint="low",
)
class TransformModule(BaseAVModule[TransformParams, TransformUniforms]):
    """
    Transform module that applies affine transformations to UV coordinates.
    Supports scale, rotate, and translate operations using a 3x3 matrix.
    """

    metadata = {
        "name": "TransformModule",
        "description": "Applies affine transformations (scale, rotate, translate) to UV coordinates using a "
        "3x3 matrix.",
        "parameters": {
            "input_texture": "ParamTexture",
            "scale": "Tuple[float, float]",
            "angle": "float",
            "pivot": "Tuple[float, float]",
            "translate": "Tuple[float, float]",
            "transform_order": "str",
        },
    }
    frag_shader_path: str = "modules/utility/shaders/transform.frag"

    def __init__(self, params: TransformParams):
        """
        Initialize Transform module.

        Args:
            params (TransformParams): Parameters for the transformation
        """
        super().__init__(params)

    def _build_transform_matrix(self) -> np.ndarray:
        """
        Build the 3x3 affine transformation matrix.

        Returns:
            np.ndarray: 3x3 transformation matrix
        """
        # Identity matrix
        matrix = np.eye(3)

        # Parse transform order (default: Scale, Rotate, Translate)
        order = self.params.transform_order.upper()

        scale_x, scale_y = self.value("scale")
        pivot_x, pivot_y = self.value("pivot")
        to_pivot = np.array([[1.0, 0.0, -pivot_x], [0.0, 1.0, -pivot_y], [0.0, 0.0, 1.0]])
        from_pivot = np.array([[1.0, 0.0, pivot_x], [0.0, 1.0, pivot_y], [0.0, 0.0, 1.0]])

        for op in order:
            if op == "S":  # Scale around the pivot
                scale = np.array([[scale_x, 0.0, 0.0], [0.0, scale_y, 0.0], [0.0, 0.0, 1.0]])
                matrix = from_pivot @ scale @ to_pivot @ matrix

            elif op == "R":  # Rotate around the pivot
                angle_rad = np.radians(self.value("angle"))
                cos_a = np.cos(angle_rad)
                sin_a = np.sin(angle_rad)
                rotate = np.array([[cos_a, -sin_a, 0.0], [sin_a, cos_a, 0.0], [0.0, 0.0, 1.0]])
                matrix = from_pivot @ rotate @ to_pivot @ matrix

            elif op == "T":  # Translate
                shift_x, shift_y = self.value("translate")
                translate = np.array([[1.0, 0.0, shift_x], [0.0, 1.0, shift_y], [0.0, 0.0, 1.0]])
                matrix = translate @ matrix

        return matrix

    def prepare_uniforms(self, t: float) -> TransformUniforms:
        """
        Return uniforms with transformation matrix.

        Args:
            t (float): Current time

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        # Build transformation matrix
        transform_matrix = self._build_transform_matrix()

        # Flatten matrix to 9 floats for shader uniform (column-major for OpenGL)
        matrix_flattened = tuple(transform_matrix.flatten("F"))

        uniforms: TransformUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_transform_matrix": matrix_flattened,
            "u_texture": self.params.input_texture,
        }

        return uniforms


if __name__ == "__main__":
    # Test the transform module
    from oblique.modules.utility.debug import DebugModule, DebugParams

    # Create a debug module as parent
    debug_params = DebugParams(width=800, height=600)
    debug_module = DebugModule(debug_params)

    params = TransformParams(
        width=800,
        height=600,
        input_texture=debug_module,
        scale=(1.5, 0.8),
        angle=17.0,  # 17 degrees (was 0.3 radians)
        pivot=(0.5, 0.5),
        translate=(0.1, -0.1),
        transform_order="SRT",
    )

    transform_module = TransformModule(params)

    print("Transform Module created successfully!")
    print(f"Parameters: {params}")
    print(f"Metadata: {transform_module.metadata}")
