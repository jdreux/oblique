"""Umbra reads AudioFeatures without advancing it itself."""

from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.processing.audio_features import AudioFeatures
from tests.processing.fakes import FakeInput


def test_umbra_takes_the_spectrum_as_a_list() -> None:
    features = AudioFeatures(FakeInput([0.5] * 44100), num_bands=64)  # type: ignore[arg-type]
    uniforms = UmbraModule(UmbraParams(width=64, height=36, audio=features)).prepare_uniforms(0.0)
    assert isinstance(uniforms["u_spectrum"], list) and len(uniforms["u_spectrum"]) == 64
    assert uniforms["u_energy"] == features.energy > 0
