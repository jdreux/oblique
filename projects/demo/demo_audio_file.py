from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.modules.audio_reactive.grid_swap_module import GridSwapModule
from oblique.modules.audio_reactive.ryoji_lines import RyojiLines, RyojiLinesParams
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.core.media_module import AspectMode, MediaModule, MediaParams
from oblique.modules.effects.barrel_distortion import BarrelDistortionModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.utility.transform import TransformModule
from oblique.processing.fft_bands import FFTBands
from oblique.processing.spectral_centroid import SpectralCentroid
from projects.demo import demo_track


def oblique_patch(width: int, height: int) -> ObliquePatch:  # type: ignore
    """
    Create a demo patch with some example modules.
    This is a demo of the audio input from file
    """

    audio_input = AudioFileInput(file_path=demo_track())

    fft_bands_processor512 = FFTBands(audio_input, num_bands=512)
    spectral_centroid_processor = SpectralCentroid(audio_input)

    # --- Source generators (take extra constructor args, not chainable targets) ---

    spectral_visualizer_module = SpectralVisualizerModule(  # noqa: F841
        SpectralVisualizerParams(width=width, height=height), fft_bands_processor512
    )
    ryoji_lines_module = RyojiLines(
        RyojiLinesParams(width=width, height=height, num_bands=2**7),
        fft_bands_processor512,
        spectral_centroid_processor,
    )

    media_module = MediaModule(
        MediaParams(
            file_path="projects/demo/media/banana-alpha.png",
            width=width,
            height=height,
            aspect_mode=AspectMode.PRESERVE,
        )
    )

    # --- Effect chain using .to() / .mix() ---

    composite_transform = (
        ryoji_lines_module.to(TransformModule, transform_order="SRT")
        .to(BarrelDistortionModule)
        .to(GridSwapModule, grid_size=0, swap_frequency=2.0, swap_phase=0.0, num_swaps=128)
        .to(FeedbackModule, feedback_strength=0.9)
        .to(LevelModule, invert=True)
        .mix(media_module, op=CompositeOp.ATOP)
        .to(FeedbackModule, feedback_strength=0, direction=(0.0, -0.001))
        .to(TransformModule, transform_order="SRT")
    )

    return ObliquePatch(audio_output=audio_input, tick_callback=lambda t: composite_transform)
