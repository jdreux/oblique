"""Every demo patch renders from a clean checkout, or says which device it is missing."""

import ast
import importlib
from pathlib import Path

import pytest

from tests.conftest import create_gpu_context

_DEMO_DIR = Path(__file__).resolve().parents[1] / "projects" / "demo"
_HARDWARE = ("demo_midi", "demo_syntakt")
_WIDTH, _HEIGHT = 320, 180


def _demo_names() -> list[str]:
    """Modules in ``projects/demo`` that define ``oblique_patch``."""
    return sorted(
        path.stem
        for path in _DEMO_DIR.glob("*.py")
        if any(
            isinstance(node, ast.FunctionDef) and node.name == "oblique_patch"
            for node in ast.parse(path.read_text()).body
        )
    )


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("oblique-cache")


@pytest.fixture(autouse=True)
def _isolated_audio(monkeypatch: pytest.MonkeyPatch, cache_dir: Path) -> None:
    monkeypatch.setenv("OBLIQUE_CACHE_DIR", str(cache_dir))
    monkeypatch.delenv("OBLIQUE_DEMO_TRACK", raising=False)


@pytest.fixture
def no_hardware(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide real MIDI ports and audio devices, so a connected machine behaves like CI."""
    import mido
    import sounddevice

    def _no_port(*args: object, **kwargs: object) -> None:
        raise OSError("unknown port")

    monkeypatch.setattr(mido, "open_input", _no_port)
    monkeypatch.setattr(mido, "get_input_names", lambda: [])
    monkeypatch.setattr(sounddevice, "query_devices", lambda *a, **k: [])


@pytest.mark.parametrize("name", [n for n in _demo_names() if n not in _HARDWARE])
def test_demo_renders_a_frame(name: str) -> None:
    from oblique.core.frame_analysis import analyze_frame
    from oblique.core.headless_renderer import HeadlessRenderer

    create_gpu_context().release()
    patch = importlib.import_module(f"projects.demo.{name}").oblique_patch(_WIDTH, _HEIGHT)
    with HeadlessRenderer(patch, _WIDTH, _HEIGHT) as renderer:
        renderer.prime_audio(t=2.0)
        frame = renderer.render_frame(2.0)

    assert frame.shape == (_HEIGHT, _WIDTH, 4)
    assert not analyze_frame(frame)["is_blank"]


@pytest.mark.parametrize("name", _HARDWARE)
def test_hardware_demo_reports_missing_device(name: str, no_hardware: None) -> None:
    from oblique.core.errors import CliError, ExitCode

    module = importlib.import_module(f"projects.demo.{name}")
    with pytest.raises(CliError) as excinfo:
        module.oblique_patch(_WIDTH, _HEIGHT)

    assert excinfo.value.exit_code == ExitCode.DEVICE


def test_demo_track_override(monkeypatch: pytest.MonkeyPatch) -> None:
    from projects.demo import demo_track

    assert Path(demo_track()).name == "groove.wav"
    monkeypatch.setenv("OBLIQUE_DEMO_TRACK", "/music/set.wav")
    assert demo_track() == "/music/set.wav"
