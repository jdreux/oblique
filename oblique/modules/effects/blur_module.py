import math
from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamTexture,
    TexturePass,
    Uniforms,
)

_SHADER = "modules/effects/shaders/blur-module.frag"
_REFERENCE_HEIGHT = 900  # blur_amount is in pixels of a frame this high
_MAX_RADIUS = 128.0
_MIN_SAMPLES = 9  # fewer do not give the bell shape
_MAX_SAMPLES = 257


@dataclass
class BlurParams(BaseAVParams):
    """Parameters for the Blur module."""

    input_texture: ParamTexture = field(
        metadata={
            "description": "Input texture to blur.",
        }
    )
    blur_amount: ParamFloat = param(
        2.5, min=0.0, max=_MAX_RADIUS, unit="px", doc="How far the blur reaches, in pixels of a 900 px high frame."
    )
    kernel_size: ParamInt = param(
        0, min=0, max=64, doc="Samples across the blur. 0 takes as many as it needs; a few show stepped copies."
    )


class BlurUniforms(Uniforms, total=True):
    u_step: tuple[float, float]
    u_samples: int
    u_input_texture: moderngl.Texture  # of the pass across


@oblique_module(
    category="effects",
    description="Gaussian blur, the same at any size. Light above 1 is kept.",
    tags=["blur", "muted", "organic"],
    cost_hint="medium",
    output="linear",
    example="source.to(BlurModule, blur_amount=12.0)",
)
class BlurModule(BaseAVModule[BlurParams, BlurUniforms]):
    """Blurs its input by ``blur_amount``: across in one pass, then down in a second."""

    metadata = {
        "name": "BlurModule",
        "description": "Applies Gaussian blur to input textures with configurable parameters.",
        "parameters": BlurParams.__annotations__,
    }
    frag_shader_path: str = _SHADER
    passes_light = True

    def __init__(self, params: BlurParams):
        super().__init__(params)
        self.width = self.params.width
        self.height = self.params.height
        self._across = TexturePass(_SHADER, name="across", filter=moderngl.LINEAR, inherit_parent_uniforms=False)

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # The blur samples between pixels, so the input must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> BlurUniforms:
        width, height = self._resolve_resolution()
        amount = min(max(self.value("blur_amount"), 0.0), _MAX_RADIUS)
        radius = amount * height / _REFERENCE_HEIGHT
        samples = int(self.value("kernel_size"))
        if samples <= 0:  # 2 px apart at 1080 px high, which linear filtering fills in; the same count at any size
            samples = min(max(math.ceil(amount * 1.2) + 1, _MIN_SAMPLES), _MAX_SAMPLES)
        spacing = 2.0 * radius / (samples - 1) if samples > 1 else 0.0
        self._across.uniforms = {
            "u_input_texture": self.params.input_texture,
            "u_step": (spacing / width, 0.0),
            "u_samples": samples,
        }
        return {
            "u_resolution": (width, height),
            "u_input_texture": self._across,
            "u_step": (0.0, spacing / height),
            "u_samples": samples,
        }
