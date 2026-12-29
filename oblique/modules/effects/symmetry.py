"""Mirror and kaleidoscope."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamStr,
    ParamTexture,
    Uniforms,
)

MODES = ("mirror_x", "mirror_y", "quad", "kaleido")  # in the order of the shader's u_mode


@dataclass
class SymmetryParams(BaseAVParams):
    """Parameters of the mirrors."""

    input_texture: ParamTexture = field(metadata={"description": "The picture to mirror."})
    mode: ParamStr = field(
        default="kaleido",
        metadata={
            "enum_values": list(MODES),
            "description": "mirror_x: the left side mirrored onto the right. mirror_y: the top onto the bottom. "
            "quad: the top left quarter in all four. kaleido: mirrored wedges around the center.",
        },
    )
    segments: ParamInt = param(6, min=1, max=32, doc="Kaleido only: how often the pattern repeats around.")
    rotation: ParamFloat = param(
        0.0,
        min=-360.0,
        max=360.0,
        unit="degrees",
        doc="Turns the picture behind the mirrors, which stay where they are.",
    )
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.5, 0.5),
        min=0.0,
        max=1.0,
        doc="Where the mirrors meet, as fractions of the frame from the bottom left.",
    )


class SymmetryUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_mode: int
    u_segments: int
    u_rotation: float
    u_center: tuple[float, float]


@oblique_module(
    category="effects",
    description="Mirrors the input left to right, top to bottom, in quarters, or as a kaleidoscope.",
    tags=["transform", "geometric", "kaleidoscope", "clean"],
    cost_hint="low",
    output="linear",
    example='source.to(SymmetryModule, mode="kaleido", segments=8, rotation=lambda: 10 * features.energy)',
)
class SymmetryModule(BaseAVModule[SymmetryParams, SymmetryUniforms]):
    """Folds the input over one or more mirrors. Outside the frame the input repeats mirrored."""

    metadata = {
        "name": "SymmetryModule",
        "description": "Mirrors and kaleidoscope.",
        "parameters": SymmetryParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/symmetry.frag"

    def __init__(self, params: SymmetryParams) -> None:
        if isinstance(params.mode, str):
            _mode_index(params.mode)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "symmetry"

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # The folds sample between pixels, so the source must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> SymmetryUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_mode": _mode_index(self._resolve_param(self.params.mode)),
            "u_segments": min(max(round(self.value("segments")), 1), 32),
            "u_rotation": self.value("rotation"),
            "u_center": self.value("center"),
        }


def _mode_index(name: str) -> int:
    if name not in MODES:
        raise ValueError(f"Unknown mode '{name}'. Use one of: {', '.join(MODES)}.")
    return MODES.index(name)
