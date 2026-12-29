from dataclasses import dataclass, field

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamFloatList, Uniforms


@dataclass
class IkedaTinyBarcodeParams(BaseAVParams):
    """Parameters for the Ikeda Tiny Barcode pattern module."""

    fft_bands: ParamFloatList = field(
        metadata={
            "description": "FFT amplitude array used to modulate barcode thresholds.",
        }
    )
    speed_scale: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Time multiplier controlling pattern animation speed.")
    pattern_intensity: ParamFloat = param(
        1.0, min=0.0, max=4.0, doc="Brightness multiplier applied to the final binary pattern."
    )
    barcode_width: ParamFloat = param(
        32.0, min=1.0, max=512.0, doc="Horizontal scaling factor for barcode element width."
    )
    noise_scale: ParamFloat = param(
        512.0, min=8.0, max=2048.0, doc="Vertical quantization scale used by the hash noise function."
    )
    threshold: ParamFloat = param(
        0.1, min=0.0, max=1.0, doc="Threshold subtracted from FFT values before pattern gating."
    )


class IkedaTinyBarcodeUniforms(Uniforms, total=True):
    u_resolution: tuple[int, int]
    u_time: float
    u_pattern_intensity: float
    u_barcode_width: float
    u_noise_scale: float
    u_threshold: float
    u_fft_bands: list[float]


@oblique_module(
    category="audio_reactive",
    description="Fine-grained flickering barcode whose density follows 512 FFT bands.",
    tags=["glitch", "geometric", "audio-reactive", "rhythmic", "monochrome", "dense"],
    cost_hint="low",
    example=(
        "barcode = IkedaTinyBarcodeModule(\n"
        "    IkedaTinyBarcodeParams(width=width, height=height, fft_bands=FFTBands(audio, num_bands=512))\n"
        ")"
    ),
    output="linear",
)
class IkedaTinyBarcodeModule(BaseAVModule[IkedaTinyBarcodeParams, IkedaTinyBarcodeUniforms]):
    """
    Ikeda Tiny Barcode module that generates a glitchy barcode pattern based on ShaderToy implementation.

    Features:
    - Glitchy barcode pattern generation
    - Configurable speed and intensity
    - GPU-accelerated pattern generation
    - Based on ShaderToy implementation: https://www.shadertoy.com/view/XtdcWS
    """

    metadata = {
        "name": "IkedaTinyBarcodeModule",
        "description": "Generates a glitchy barcode pattern inspired by Ikeda's work, adapted from ShaderToy.",
        "parameters": {
            "speed_scale": float,
            "pattern_intensity": float,
            "barcode_width": float,
            "noise_scale": float,
            "threshold": float,
            "fft_bands": list[float],
        },
    }
    frag_shader_path = "modules/audio_reactive/shaders/ikeda-tiny-barcode.frag"

    def __init__(self, params: IkedaTinyBarcodeParams):
        super().__init__(params)

    def prepare_uniforms(self, t: float) -> IkedaTinyBarcodeUniforms:
        """
        Return uniforms for rendering.

        Args:
            t (float): Current time in seconds

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        uniforms: IkedaTinyBarcodeUniforms = {
            "u_resolution": self._resolve_resolution(),
            "u_time": t * self.value("speed_scale"),
            "u_pattern_intensity": self.value("pattern_intensity"),
            "u_barcode_width": self.value("barcode_width"),
            "u_noise_scale": self.value("noise_scale"),
            "u_threshold": self.value("threshold"),
            "u_fft_bands": self._resolve_param(self.params.fft_bands),
        }

        return uniforms
