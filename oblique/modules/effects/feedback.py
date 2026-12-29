from dataclasses import dataclass, field

import moderngl

from oblique.core.frame import current_frame, frame_serial
from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamTexture, Uniforms

_RATE = 60.0  # feedback_strength and direction are per 1/_RATE s
_FLOOR = 1e-4  # linear light taken off a trail per 1/_RATE s, so that it ends in true black


@dataclass
class FeedbackParams(BaseAVParams):
    """Parameters for the Feedback module."""

    input_texture: ParamTexture = field(
        metadata={
            "description": "Current frame texture blended with the feedback buffer.",
        }
    )
    feedback_strength: ParamFloat = param(
        0.97, min=0.0, max=1.0, doc="Share of the trail left after 1/60 s. 1 never fades."
    )
    direction: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-1.0, max=1.0, doc="Drift of the trail per 1/60 s, in frame widths and heights."
    )


class FeedbackUniforms(Uniforms, total=True):
    u_decay: float
    u_gain: float
    u_floor: float
    u_resolution: tuple[int, int]
    u_input_texture: moderngl.Texture
    u_direction: tuple[float, float]


@oblique_module(
    category="effects",
    description="Trails: each frame is added to what is left of the ones before. Fades at the same rate at any fps.",
    tags=["feedback", "trails", "evolving"],
    cost_hint="low",
    output="linear",
    example="source.to(FeedbackModule, feedback_strength=0.92, direction=(0.0, 0.002))",
)
class FeedbackModule(BaseAVModule[FeedbackParams, FeedbackUniforms]):
    """
    Feedback module that provides access to the previous frame's output via a ping-pong texture pass.
    Enables feedback loops for effects like trails, motion blur, and recursive patterns.
    """

    metadata = {
        "name": "FeedbackModule",
        "description": "Provides previous frame texture for feedback effects like trails and motion blur.",
        "parameters": FeedbackParams.__annotations__,
    }
    frag_shader_path: str = "modules/effects/shaders/feedback.frag"
    ping_pong: bool = True
    previous_uniform_name: str = "u_feedback_texture"
    passes_light = True

    def __init__(self, params: FeedbackParams):
        super().__init__(params)

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # A drift of less than a pixel still moves the trail only if it is sampled between pixels.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> FeedbackUniforms:
        """
        Return the uniforms needed for rendering.
        """
        dt = current_frame().dt if frame_serial() is not None else 1.0 / _RATE
        steps = max(dt, 0.0) * _RATE  # how many 1/60 s this frame stands for
        strength = min(max(self.value("feedback_strength"), 0.0), 1.0)
        decay = strength**steps
        x, y = self.value("direction")
        uniforms: FeedbackUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_decay": decay,
            # What holds still builds up to the same brightness at any frame rate
            "u_gain": (1.0 - decay) / (1.0 - strength) if strength < 1.0 else steps,
            "u_floor": _FLOOR * steps if strength < 1.0 else 0.0,
            "u_direction": (x * steps, y * steps),
        }

        return uniforms
