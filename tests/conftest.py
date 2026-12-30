"""Shared pytest fixtures."""

import os
import sys
import tempfile
import threading
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.utils.stubs import load_module

_ROOT = Path(__file__).resolve().parents[1]
_SUITES_NOTE = "extended tests left out: they are for major releases, and run with --extended"
_LEFT_OUT = pytest.StashKey[int]()
_PROJECT_PACKAGES = {"oblique", "projects"}


def _project_modules() -> list[str]:
    return [name for name in sys.modules if name.partition(".")[0] in _PROJECT_PACKAGES]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--extended", action="store_true", help="run the extended suite too, for a major release")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "extended: slow or exhaustive; runs only with --extended")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--extended"):
        return
    left_out = [item for item in items if item.get_closest_marker("extended")]
    if left_out:
        items[:] = [item for item in items if not item.get_closest_marker("extended")]
        config.hook.pytest_deselected(items=left_out)
        config.stash[_LEFT_OUT] = len(left_out)


def pytest_terminal_summary(terminalreporter, config: pytest.Config) -> None:
    if config.stash.get(_LEFT_OUT, 0):
        terminalreporter.write_line(f"{config.stash[_LEFT_OUT]} {_SUITES_NOTE}")


class DummyTexture:
    def __init__(self, size=(1, 1)):
        self.size = size
        self.filter = None
        self.repeat_x = False
        self.repeat_y = False

    def use(self, location: int = 0) -> None:
        pass

    def release(self) -> None:
        pass


class DummyProgram(dict):
    def release(self) -> None:
        pass


class DummyBuffer:
    def release(self) -> None:
        pass


class DummyVAO:
    def release(self) -> None:
        pass

    def render(self, *args) -> None:
        pass


class DummyFramebuffer:
    def clear(self, *args) -> None:
        pass

    def use(self) -> None:
        pass

    def release(self) -> None:
        pass


class DummyScreen(DummyFramebuffer):
    size = (1, 1)


class DummyContext:
    screen = DummyScreen()

    def program(self, vertex_shader: str, fragment_shader: str) -> DummyProgram:
        return DummyProgram()

    def buffer(self, data: bytes) -> DummyBuffer:
        return DummyBuffer()

    def simple_vertex_array(self, program: DummyProgram, vbo: DummyBuffer, *attrs) -> DummyVAO:
        return DummyVAO()

    def texture(self, size, components, dtype, alignment):
        return DummyTexture(size)

    def framebuffer(self, color_attachments):
        return DummyFramebuffer()

    def clear(self, *args):
        pass

    viewport = (0, 0, 0, 0)


class DummyError(Exception):
    pass


def _fake_glfw(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake window library."""
    monkeypatch.setitem(
        sys.modules,
        "glfw",
        types.SimpleNamespace(
            CONTEXT_VERSION_MAJOR=3,
            CONTEXT_VERSION_MINOR=3,
            OPENGL_PROFILE=0,
            OPENGL_CORE_PROFILE=0,
            _GLFWwindow=object,
            init=lambda: True,
            window_hint=lambda *a, **k: None,
            create_window=lambda *a, **k: object(),
            make_context_current=lambda *a, **k: None,
            window_should_close=lambda win: True,
            terminate=lambda: None,
            get_monitors=lambda: [],
            get_monitor_name=lambda m: "Monitor",
            get_video_mode=lambda m: types.SimpleNamespace(size=(800, 600), refresh_rate=60),
            get_monitor_pos=lambda m: (0, 0),
            get_monitor_workarea=lambda m: (0, 0, 800, 600),
            set_window_pos=lambda *a, **k: None,
            poll_events=lambda: None,
            swap_buffers=lambda win: None,
            VISIBLE=0,
            AUTO_ICONIFY=0,
            destroy_window=lambda win: None,
            get_window_size=lambda win: (1, 1),
            get_framebuffer_size=lambda win: (1, 1),
            swap_interval=lambda interval: None,
            get_primary_monitor=lambda: None,
        ),
    )


def _fake_moderngl(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake GPU library."""
    monkeypatch.setitem(
        sys.modules,
        "moderngl",
        types.SimpleNamespace(
            Texture=DummyTexture,
            Program=DummyProgram,
            Buffer=DummyBuffer,
            VertexArray=DummyVAO,
            Context=DummyContext,
            Error=DummyError,
            create_context=lambda *a, **k: DummyContext(),
            NEAREST=0,
            LINEAR=1,
            TRIANGLE_STRIP=0,
        ),
    )


def _fake_sounddevice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake audio output library."""

    class DummyOutputStream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def write(self, chunk):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=DummyOutputStream))


def _fake_core(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bare ``oblique.core`` package with a silent logger and a fresh renderer."""
    core_pkg = types.ModuleType("oblique.core")
    core_pkg.__path__ = [str(_ROOT / "oblique/core")]
    monkeypatch.setitem(sys.modules, "oblique.core", core_pkg)
    logger_stub = types.ModuleType("oblique.core.logger")
    logger_stub.error = lambda *a, **k: None
    logger_stub.warning = lambda *a, **k: None
    logger_stub.info = lambda *a, **k: None
    logger_stub.debug = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "oblique.core.logger", logger_stub)

    load_module("oblique.core.renderer", _ROOT / "oblique/core" / "renderer.py")


def _fake_audio_input(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bare ``oblique.inputs`` packages with a fake audio input base class."""
    base_mod = types.ModuleType("oblique.inputs.audio.core.base_audio_input")

    class DummyBaseAudioInput:
        sample_rate = 48000
        num_channels = 2
        device_name = "dummy"

        def __init__(self, chunk_size: int = 1) -> None:
            self.chunk_size = chunk_size

        def start(self) -> None:  # pragma: no cover - stub method
            pass

        def stop(self) -> None:  # pragma: no cover - stub method
            pass

        def read(self, channels=None):  # pragma: no cover - stub method
            return None

        def peek(self, n_buffers: int = 1, channels=None):  # pragma: no cover - stub method
            return None

    base_mod.BaseAudioInput = DummyBaseAudioInput

    inputs_pkg = types.ModuleType("oblique.inputs")
    inputs_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "oblique.inputs", inputs_pkg)
    audio_pkg = types.ModuleType("oblique.inputs.audio")
    audio_pkg.__path__ = [str(_ROOT / "oblique/inputs/audio")]  # the timeline is plain NumPy
    monkeypatch.setitem(sys.modules, "oblique.inputs.audio", audio_pkg)
    audio_core_pkg = types.ModuleType("oblique.inputs.audio.core")
    audio_core_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "oblique.inputs.audio.core", audio_core_pkg)
    monkeypatch.setitem(sys.modules, "oblique.inputs.audio.core.base_audio_input", base_mod)


def _fake_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bare ``oblique.modules`` packages, to avoid their heavy imports."""
    modules_pkg = types.ModuleType("oblique.modules")
    modules_pkg.__path__ = [str(_ROOT / "oblique/modules")]
    monkeypatch.setitem(sys.modules, "oblique.modules", modules_pkg)
    modules_core_pkg = types.ModuleType("oblique.modules.core")
    modules_core_pkg.__path__ = [str(_ROOT / "oblique/modules" / "core")]
    monkeypatch.setitem(sys.modules, "oblique.modules.core", modules_core_pkg)
    load_module("oblique.modules.core.base_av_module", _ROOT / "oblique/modules" / "core" / "base_av_module.py")


# Order matters: the renderer and base module bind to the fakes installed before them.
_FAKES = (
    _fake_glfw,
    _fake_moderngl,
    _fake_sounddevice,
    _fake_core,
    _fake_audio_input,
    _fake_modules,
)


@pytest.fixture
def stubbed_deps(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run one test against fake ``moderngl``, ``glfw`` and ``sounddevice``.

    Project modules imported earlier are hidden so that imports inside the test bind to the
    fakes. Anything imported during the test is dropped afterwards, and ``monkeypatch`` then
    restores the hidden modules.
    """
    for name in _project_modules():
        monkeypatch.delitem(sys.modules, name)
    for install in _FAKES:
        install(monkeypatch)
    yield
    for name in _project_modules():
        del sys.modules[name]


@pytest.fixture(scope="session")
def audio_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An ``OBLIQUE_CACHE_DIR`` that tests share, as making the test track takes seconds."""
    return tmp_path_factory.mktemp("audio_cache")


@pytest.fixture(autouse=True)
def _own_config_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reads or writes the user's ``~/.config``."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("config")))


@pytest.fixture(autouse=True, scope="session")
def _own_run_dir() -> Iterator[None]:
    """No test sees or touches the user's running shows. The path is short, as that of a socket must be."""
    with tempfile.TemporaryDirectory(prefix="oblique-", dir="/tmp") as folder, pytest.MonkeyPatch.context() as patch:
        patch.setenv("OBLIQUE_RUN_DIR", folder)
        yield


@pytest.fixture(autouse=True, scope="session")
def _released_contexts_hand_over() -> Iterator[None]:
    """On a Mac, releasing a context leaves none current: go back to the thread's newest one still alive."""
    if sys.platform != "darwin":
        yield
        return
    import moderngl

    alive: list[tuple[int, moderngl.Context]] = []
    create, release = moderngl.create_context, moderngl.Context.release

    def create_and_note(*args, **kwargs):
        ctx = create(*args, **kwargs)
        alive.append((threading.get_ident(), ctx))
        return ctx

    def release_and_hand_over(self) -> None:
        release(self)
        alive[:] = [(thread, ctx) for thread, ctx in alive if ctx is not self]
        mine = [ctx for thread, ctx in alive if thread == threading.get_ident()]
        if mine:
            mine[-1].__enter__()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(moderngl, "create_context", create_and_note)
        patch.setattr(moderngl.Context, "release", release_and_hand_over)
        yield


def create_gpu_context():
    """Return a real headless context, or fail/skip the current test.

    ``OBLIQUE_REQUIRE_GPU=1`` turns an unavailable GPU into a failure.
    """
    from oblique.core import gl_context

    try:
        return gl_context.create_headless_context()
    except RuntimeError as exc:
        reason = str(exc)

    if os.environ.get("OBLIQUE_REQUIRE_GPU") == "1":
        pytest.fail(f"OBLIQUE_REQUIRE_GPU=1 but no GPU context: {reason}")
    pytest.skip(f"No headless GPU context: {reason}")


# Module scope: a context is only current until another one is created.
@pytest.fixture(scope="module")
def gpu():
    """A headless ModernGL context."""
    ctx = create_gpu_context()
    yield ctx
    ctx.release()


@pytest.fixture(autouse=True)
def _no_leftover_audio_threads():
    """A live source that a test leaves open would go on looking for its device during later tests."""
    yield
    devices = sys.modules.get("oblique.inputs.audio.devices")
    if devices is not None and hasattr(devices, "stop_all"):
        devices.stop_all()
        devices.set_missing_ok(False)
