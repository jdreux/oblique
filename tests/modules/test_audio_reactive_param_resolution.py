import sys
import types
from pathlib import Path

import pytest

from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.usefixtures("stubbed_deps")


def _ensure_fft_bands_stub() -> None:
    processing_pkg = sys.modules.get("oblique.processing")
    if processing_pkg is None or not hasattr(processing_pkg, "__path__"):
        processing_pkg = types.ModuleType("oblique.processing")
        processing_pkg.__path__ = [str(ROOT / "oblique/processing")]
        sys.modules["oblique.processing"] = processing_pkg

    if "oblique.processing.fft_bands" not in sys.modules:
        fft_bands_mod = types.ModuleType("oblique.processing.fft_bands")

        class FFTBands:
            pass

        fft_bands_mod.FFTBands = FFTBands
        sys.modules["oblique.processing.fft_bands"] = fft_bands_mod


def test_spectral_visualizer_resolves_callable_params():
    _ensure_fft_bands_stub()
    module = load_module(
        "oblique.modules.audio_reactive.spectral_visualizer",
        ROOT / "oblique/modules/audio_reactive/spectral_visualizer.py",
    )

    calls: dict[str, int] = {"width": 0, "height": 0, "num_bands": 0}

    def _mark(name: str, value: int):
        def _resolver() -> int:
            calls[name] += 1
            return value

        return _resolver

    params = module.SpectralVisualizerParams(
        width=_mark("width", 320),
        height=_mark("height", 200),
        num_bands=_mark("num_bands", 64),
    )

    class DummyBands:
        def process(self) -> list[float]:
            return [0.4, 0.2]

    visualizer = module.SpectralVisualizerModule(
        params=params,
        band_levels_processor=DummyBands(),
    )
    uniforms = visualizer.prepare_uniforms(1.0)

    assert uniforms["u_resolution"] == (320, 200)
    assert uniforms["u_num_bands"] == 64
    assert uniforms["u_bands"][:2] == [0.4, 0.2]
    assert len(uniforms["u_bands"]) == module.SHADER_BANDS_SIZE
    assert calls == {"width": 1, "height": 1, "num_bands": 1}
