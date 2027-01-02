from dataclasses import dataclass

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms


@dataclass
class BlueBackNGrayParams(BaseAVParams):
    n_circles: ParamInt = param(32, min=1, max=64, doc="Number of concentric circles in the source pass.")
    mod_depth: ParamFloat = param(0.6, min=0.0, max=1.0, doc="How far audio_level widens the rings.")
    audio_level: ParamFloat = param(0.0, min=0.0, max=1.0, doc="Loudness that widens the rings; drive it from audio.")
    strip_offset: ParamFloat = param(
        3.0, min=-200.0, max=200.0, doc="Vertical shift of the strips, in pixels of a frame 900 high."
    )


class BlueBackNGrayUniforms(Uniforms, total=True):
    u_n_circles: int
    u_mod_depth: float
    u_audio_level: float
    u_strip_offset: float


@oblique_module(
    category="audio_reactive",
    description="Thin grey rings on white, cut into shifted vertical strips.",
    tags=["geometric", "audio-reactive", "minimal", "monochrome"],
    cost_hint="low",
    example=(
        "rings = BlueBackNGrayModule(\n"
        "    BlueBackNGrayParams(width=width, height=height, audio_level=NormalizedAmplitudeOperator(audio))\n"
        ")"
    ),
)
class BlueBackNGrayModule(BaseAVModule[BlueBackNGrayParams, BlueBackNGrayUniforms]):
    """
    Thin grey rings on white, cut into shifted vertical strips.
    """

    metadata = {
        "name": "BlueBackNGray",
        "description": "Concentric circles with gray edges and vertical strips offset effect",
        "parameters": BlueBackNGrayParams.__annotations__,
    }
    frag_shader_path: str = "modules/audio_reactive/shaders/blue-back-n-gray-final.frag"

    def prepare_uniforms(self, t: float) -> BlueBackNGrayUniforms:
        return BlueBackNGrayUniforms(
            u_resolution=self._resolve_resolution(),
            u_n_circles=self.value("n_circles"),
            u_mod_depth=self.value("mod_depth"),
            u_audio_level=self.value("audio_level"),
            u_strip_offset=self.value("strip_offset"),
        )
