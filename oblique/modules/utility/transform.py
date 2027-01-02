from dataclasses import dataclass, field
from typing import Tuple

import moderngl
import numpy as np

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms

OUTSIDE = ("black", "mirror", "smear")  # in the order of the shader's u_outside


@dataclass
class TransformParams(BaseAVParams):
    input_texture: ParamTexture = field(
        metadata={
            "description": "Input texture to transform in UV space.",
        }
    )
    scale: tuple[ParamFloat, ParamFloat] = param(
        (1.0, 1.0), min=0.0, max=8.0, doc="X/Y scale multipliers applied in the transform matrix."
    )
    angle: ParamFloat = param(0.0, min=-360.0, max=360.0, doc="Rotation angle in degrees.")
    pivot: tuple[ParamFloat, ParamFloat] = param(
        (0.5, 0.5), min=0.0, max=1.0, doc="Normalized pivot point used for scaling and rotation."
    )
    translate: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-1.0, max=1.0, doc="Normalized UV translation offset (x, y)."
    )
    transform_order: str = field(
        default="SRT",
        metadata={
            "description": "Order of affine operations (permutation of S, R, T).",
            "enum_values": ["SRT", "STR", "RST", "RTS", "TSR", "TRS"],
        },
    )
    outside: str = field(
        default="black",
        metadata={
            "description": "What shows beyond the edges of the input. smear draws its last pixels out.",
            "enum_values": list(OUTSIDE),
        },
    )


class TransformUniforms(Uniforms, total=True):
    u_transform_matrix: Tuple[
        Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]
    ]  # 3x3 matrix as mat3
    u_texture: moderngl.Texture
    u_outside: int


@oblique_module(
    category="utility",
    description="Scales, rotates and moves where the input is sampled, so scale above 1 shows it smaller.",
    tags=["transform", "clean", "static"],
    cost_hint="low",
    output="linear",
    example="source.to(TransformModule, angle=20.0, scale=(1.3, 1.3))",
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
            "outside": "str",
        },
    }
    frag_shader_path: str = "modules/utility/shaders/transform.frag"
    passes_light = True

    def __init__(self, params: TransformParams):
        """
        Initialize Transform module.

        Args:
            params (TransformParams): Parameters for the transformation
        """
        if params.outside not in OUTSIDE:
            raise ValueError(f"Unknown outside '{params.outside}'. Use one of: {', '.join(OUTSIDE)}.")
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
            "u_outside": OUTSIDE.index(self.params.outside),
        }

        return uniforms
