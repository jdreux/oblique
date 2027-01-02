"""Clouds, veins and grains: raw matter to light, cut, warp and reveal with."""

from __future__ import annotations

from dataclasses import dataclass, field

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamStr, Uniforms

KINDS = ("cloud", "vein", "grain")  # in the order of the shader's u_kind


@dataclass
class FieldParams(BaseAVParams):
    """Parameters of the field."""

    kind: ParamStr = field(
        default="cloud",
        metadata={
            "enum_values": list(KINDS),
            "description": "cloud: soft billows. vein: thin bright ridges that branch. grain: packed round cells.",
        },
    )
    scale: ParamFloat = param(3.0, min=0.2, max=60.0, doc="Large forms per frame height.")
    detail: ParamFloat = param(5.0, min=1.0, max=8.0, doc="Layers of ever finer forms. Fractions fade the last one in.")
    rough: ParamFloat = param(0.5, min=0.0, max=1.0, doc="Strength of the finer forms.")
    stretch: ParamFloat = param(
        1.0, min=1.0, max=40.0, doc="How much longer than wide the forms are: strata, brushed metal, rain."
    )
    angle: ParamFloat = param(0.0, min=-360.0, max=360.0, unit="deg", doc="Direction of the stretch, anticlockwise.")
    warp: ParamFloat = param(0.0, min=0.0, max=2.0, doc="How far the field folds into itself, like smoke or marble.")
    level: ParamFloat = param(
        0.5, min=0.0, max=1.0, doc="How much of the frame is filled: low leaves islands in black."
    )
    contrast: ParamFloat = param(1.0, min=0.1, max=10.0, doc="From soft gradients to hard-edged islands.")
    speed: ParamFloat = param(0.1, min=-4.0, max=4.0, doc="How fast the forms change in place.")
    drift: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-4.0, max=4.0, doc="Where the field has moved to, right and up, in frame heights."
    )
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness in linear light.")


class FieldUniforms(Uniforms, total=True):
    u_kind: int
    u_scale: float
    u_detail: float
    u_rough: float
    u_stretch: float
    u_angle: float
    u_warp: float
    u_level: float
    u_contrast: float
    u_phase: float
    u_drift: tuple[float, float]
    u_intensity: float


@oblique_module(
    category="generative",
    description="Clouds, branching veins or packed grains, from mist to hard islands: material, matte or map.",
    tags=["texture", "organic", "generator", "evolving"],
    cost_hint="low",
    output="linear",
    example='FieldModule(FieldParams(width=width, height=height, kind="vein", warp=0.6)).to(ReliefModule).finish()',
)
class FieldModule(BaseAVModule[FieldParams, FieldUniforms]):
    """A field of brightness from 0 to 1 (times ``intensity``), the same at any size of the frame."""

    metadata = {"name": "FieldModule", "description": "Noise with form.", "parameters": FieldParams.__annotations__}
    frag_shader_path = "modules/generative/shaders/field.frag"

    def __init__(self, params: FieldParams) -> None:
        if isinstance(params.kind, str):
            _kind_index(params.kind)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "field"

    def prepare_uniforms(self, t: float) -> FieldUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_kind": _kind_index(self._resolve_param(self.params.kind)),
            "u_scale": max(self.value("scale"), 0.01),
            "u_detail": min(max(self.value("detail"), 1.0), 8.0),
            "u_rough": min(max(self.value("rough"), 0.0), 1.0),
            "u_stretch": max(self.value("stretch"), 1.0),
            "u_angle": self.value("angle"),
            "u_warp": max(self.value("warp"), 0.0),
            "u_level": min(max(self.value("level"), 0.0), 1.0),
            "u_contrast": max(self.value("contrast"), 0.01),
            "u_phase": self.phase("speed", t),
            "u_drift": self.value("drift"),
            "u_intensity": max(self.value("intensity"), 0.0),
        }


def _kind_index(name: str) -> int:
    if name not in KINDS:
        raise ValueError(f"Unknown kind '{name}'. Use one of: {', '.join(KINDS)}.")
    return KINDS.index(name)
