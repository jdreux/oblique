"""The audit of effects, composition, core, generative and utility: docs/module-audit.md.

Each module has one golden frame here. After an intended change, regenerate them with
``OBLIQUE_UPDATE_GOLDEN=1 python -m pytest tests/modules/test_library_audit.py``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from oblique import BaseAVModule, BaseAVParams, CompositeOp, ObliquePatch
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.params import numeric_fields
from oblique.core.paths import resolve_asset_path
from oblique.core.registry import discover_modules, search_modules
from oblique.modules.core.media_module import AspectMode, MediaModule, MediaParams
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.barrel_distortion import BarrelDistortionModule
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.grade import GradeModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.effects.polka_dots import PolkaDotsModule, PolkaDotsParams
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams
from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams
from oblique.modules.utility.debug import DebugModule, DebugParams
from oblique.modules.utility.shadertoy_importer import ShadertoyModule, ShadertoyParams
from oblique.modules.utility.transform import TransformModule
from oblique.testing import golden
from oblique.toolkit import check_patch, list_modules
from tests.conftest import create_gpu_context
from tests.module_bar import assert_module_bar, lines

Build = Callable[[int, int], BaseAVModule]


@pytest.fixture(scope="module", autouse=True)
def require_gpu() -> None:
    create_gpu_context().release()


def size(width: int, height: int) -> dict:
    return {"width": width, "height": height}


def media(width: int, height: int, **values) -> MediaModule:
    values.setdefault("file_path", str(resolve_asset_path("assets/catalog_image.png")))
    return MediaModule(MediaParams(**size(width, height), **values))


def noise(width: int, height: int, **values) -> VisualNoiseModule:
    return VisualNoiseModule(VisualNoiseParams(**size(width, height), **values))


def cube(width: int, height: int, **values) -> RotatingCube:
    return RotatingCube(RotatingCubeParams(**size(width, height), **values))


def calabi(width: int, height: int, **values) -> CalabiYau:
    return CalabiYau(CalabiYauParams(**size(width, height), **values))


def shadertoy(width: int, height: int) -> ShadertoyModule:
    shader = "assets/catalog_shadertoy.frag"
    return ShadertoyModule(
        ShadertoyParams(**size(width, height), frag_shader_path=shader, iChannel0=lines(width, height))
    )


MODULES: dict[str, Build] = {
    "BarrelDistortionModule": lambda w, h: lines(w, h).to(BarrelDistortionModule),
    "BlurModule": lambda w, h: lines(w, h).to(BlurModule, blur_amount=12.0),
    "CalabiYau": calabi,
    "CompositeModule": lambda w, h: lines(w, h).mix(media(w, h), op=CompositeOp.SCREEN),
    "DebugModule": lambda w, h: DebugModule(DebugParams(**size(w, h), number=1.0)),
    "FeedbackModule": lambda w, h: media(w, h).to(FeedbackModule, direction=(0.0, 0.004)),
    "LevelModule": lambda w, h: lines(w, h).to(LevelModule, contrast=1.5),
    "MediaModule": media,
    "PolkaDotsModule": lambda w, h: PolkaDotsModule(PolkaDotsParams(**size(w, h))),
    "RotatingCube": lambda w, h: cube(w, h, cube_size=0.4),
    "ShadertoyModule": shadertoy,
    # Turned hard edges are resampled and differ by up to 2.5% of pixels between sizes, so the probe only zooms
    "TransformModule": lambda w, h: media(w, h).to(TransformModule, scale=(1.5, 1.5)),
    "VisualNoiseModule": noise,
}


def render(build: Build, width: int = 320, height: int = 180, count: int = 8, fps: float = 30) -> np.ndarray:
    """The RGBA of the last of *count* frames, as the module draws it, so light above 1 is kept."""
    module = build(width, height)
    patch = ObliquePatch(tick_callback=lambda t: module)
    textures: list = []
    keep = module.render_texture
    module.render_texture = lambda *args, **kwargs: textures.append(keep(*args, **kwargs)) or textures[-1]
    with HeadlessRenderer(patch, width, height) as renderer:
        for _ in renderer.iter_frames([i / fps for i in range(count)], fps):
            pass
        texture = textures[-1]
        data = np.frombuffer(texture.read(), dtype="f2" if texture.dtype == "f2" else "u1")
        pixels = data.reshape(texture.height, texture.width, texture.components).astype(np.float32)
        return pixels if texture.dtype == "f2" else pixels / 255.0


@pytest.mark.extended
@pytest.mark.parametrize("name", sorted(MODULES))
def test_module_bar(name: str) -> None:
    assert_module_bar(MODULES[name])


def test_every_audited_module_is_covered() -> None:
    folders = ("effects", "composition", "core", "generative", "utility")
    audited = {spec.name for spec in discover_modules().values() if spec.module_class.split(".")[2] in folders} - {
        "BloomModule",
        "GradeModule",
        "BloomGradeModule",
        "DisplaceModule",
        "EchoModule",
        "FlowFieldModule",
        "PaletteModule",
        "ShapesModule",
        "SymmetryModule",
        "StrokesModule",
        "FieldModule",
        "GrowthModule",
        "ReliefModule",
        "WaterModule",
        "FrontsModule",
        "TearModule",
        "MatteModule",
        "FramingModule",
    }  # built to the bar, each with a test file and golden frames of its own
    assert audited == set(MODULES)


@pytest.mark.parametrize("name", sorted(MODULES))
def test_golden_frame(name: str) -> None:
    frame = (np.clip(render(MODULES[name])[::-1, :, :3], 0.0, 1.0) * 255).round().astype(np.uint8)
    path = golden.GOLDEN_ROOT / golden.current_platform() / f"module_{name}.png"
    if os.environ.get("OBLIQUE_UPDATE_GOLDEN"):
        Image.fromarray(frame).save(path, optimize=True)
    result = golden.diff(golden.load_frame(path), frame)
    assert result.matches, f"{name}: {result}"


# -- every value does something -------------------------------------------------

# How to build a module so that the value under test can show: (module, extra values)
_PROBES: dict[str, Callable[[int, int, dict], BaseAVModule]] = {
    "BarrelDistortionModule": lambda w, h, v: lines(w, h).to(BarrelDistortionModule, **{"strength": 0.8, **v}),
    "BlurModule": lambda w, h, v: lines(w, h).to(BlurModule, **{"blur_amount": 128.0, **v}),
    "CalabiYau": lambda w, h, v: calabi(w, h, **{"amplitude": 0.5, **v}),
    "CompositeModule": lambda w, h, v: lines(w, h).mix(media(w, h), **{"amount": v["mix"]}),
    "DebugModule": lambda w, h, v: DebugModule(DebugParams(**size(w, h), **v)),
    "FeedbackModule": lambda w, h, v: cube(w, h, speed=3.0).to(FeedbackModule, **v),
    "LevelModule": lambda w, h, v: media(w, h).to(LevelModule, **v),
    "PolkaDotsModule": lambda w, h, v: PolkaDotsModule(PolkaDotsParams(**size(w, h), **v)),
    "RotatingCube": lambda w, h, v: cube(w, h, **{"amplitude": 0.8, "explode": 0.5, "cube_size": 0.3, **v}),
    "TransformModule": lambda w, h, v: lines(w, h).to(TransformModule, **{"scale": (0.6, 0.8), "angle": 30.0, **v}),
    "VisualNoiseModule": lambda w, h, v: noise(w, h, **v),
}
# Ends of a range that happen to look the same, such as a full turn
_ENDS = {
    "angle": (0.0, 90.0),
    "number": (0.0, 1.0),
    "hue_shift": (0.0, 0.5),
    "direction": (0.0, 0.01),
    "kernel_size": (0, 3),
    "translate": (0.0, 0.25),
}


def _values() -> list[tuple[str, str]]:
    found = []
    for name, spec in discover_modules().items():
        if name in _PROBES:
            params = [p for p in spec.params if p.min is not None and p.semantic != "texture"]
            found += [(name, p.name) for p in params]
    return sorted(found)


@pytest.mark.extended
@pytest.mark.parametrize(("name", "value"), _values())
def test_every_value_changes_the_picture(name: str, value: str) -> None:
    probe = _PROBES[name]
    spec = next(p for p in discover_modules()[name].params if p.name == value)
    low, high = _ENDS.get(value, (spec.min, spec.max))
    if isinstance(spec.default, tuple):
        low, high = (low, low), (high, high)
    elif "int" in spec.type.lower():
        low, high = int(low), int(high)
    if value == "invert":
        low, high = False, True
    a, b = (render(lambda w, h, v=v: probe(w, h, {value: v})) for v in (low, high))
    assert np.abs(a - b).max() > 0.02, f"{name}.{value} has no effect"


@pytest.mark.parametrize("value", [("noise_size", "small", "large"), ("color_mode", "gray", "rgba")])
def test_noise_choices_change_the_picture(value) -> None:
    name, a, b = value
    assert (
        np.abs(render(lambda w, h: noise(w, h, **{name: a})) - render(lambda w, h: noise(w, h, **{name: b}))).max() > 0
    )


def test_every_number_is_declared_with_its_range() -> None:
    for name, build in MODULES.items():
        for number in numeric_fields(type(build(64, 36).params)):
            assert number.min is not None and number.max is not None and number.doc, f"{name}.{number.name}"


# -- what each fix claims -------------------------------------------------------


@pytest.mark.parametrize("mode", list(AspectMode))
def test_media_aspect_modes(mode: AspectMode, tmp_path: Path) -> None:
    Image.new("RGB", (100, 100), "white").save(tmp_path / "square.png")
    frame = render(lambda w, h: media(w, h, file_path=str(tmp_path / "square.png"), aspect_mode=mode))
    lit = frame[..., 0] > 0.5
    left, right = lit[:, :60].mean(), lit[:, -60:].mean()
    expected = {
        AspectMode.STRETCH: (1.0, 1.0),
        AspectMode.COVER: (1.0, 1.0),
        AspectMode.PRESERVE: (0.0, 0.0),  # bars left and right
        AspectMode.FILL: (1.0, 0.0),  # against the left edge
    }[mode]
    assert (left, right) == pytest.approx(expected, abs=0.1)


def test_media_takes_the_aspect_mode_by_name() -> None:
    """The names are what ``describe`` lists, and what a patch author types."""
    path = str(resolve_asset_path("assets/catalog_image.png"))

    assert media(64, 36, file_path=path, aspect_mode="cover").params.aspect_mode is AspectMode.COVER
    with pytest.raises(ValueError, match="stretch, preserve, cover, fill"):
        media(64, 36, file_path=path, aspect_mode="zoom")


def test_media_is_linear_and_grading_it_gives_the_image_back() -> None:
    plain = {"tonemap": "none", "fringe": 0.0, "vignette": 0.0, "grain": 0.0, "dither": False}
    frame = render(lambda w, h: media(w, h).to(GradeModule, **plain), 320, 180)[::-1, :, :3]
    image = np.asarray(Image.open(resolve_asset_path("assets/catalog_image.png")).convert("RGB")) / 255.0
    assert np.abs(frame - image).mean() < 0.005


def test_light_above_one_passes_through() -> None:
    bright = lambda w, h: lines(w, h).mix(lines(w, h), amount=1.0, op=CompositeOp.ADD)  # noqa: E731
    peak = render(bright)[..., :3].max()
    assert peak > 1.2
    for module in (TransformModule, BarrelDistortionModule, LevelModule, FeedbackModule):
        assert render(lambda w, h: bright(w, h).to(module))[..., :3].max() == pytest.approx(peak, rel=0.1), module
    assert render(lambda w, h: bright(w, h).to(BlurModule, blur_amount=2.0))[..., :3].max() > 1.0


def test_screen_is_unchanged_up_to_one_and_keeps_brighter_light() -> None:
    class Flat(BaseAVModule):
        frag_shader_path = str(Path(__file__).with_name("field.frag"))

        def __init__(self, w: int, h: int, level: float) -> None:
            super().__init__(BaseAVParams(**size(w, h)))
            self.level = level

        def prepare_uniforms(self, t: float) -> dict:
            return {"u_level": self.level, "u_ramp": 0}

    def screen(a: float, b: float) -> float:
        build = lambda w, h: Flat(w, h, a).mix(Flat(w, h, b), amount=1.0, op=CompositeOp.SCREEN)  # noqa: E731
        return float(render(build, 16, 8, count=1)[4, 8, 0])

    assert screen(0.5, 0.5) == pytest.approx(0.75, abs=0.002)
    assert screen(4.0, 0.0) == pytest.approx(4.0, abs=0.01)
    assert screen(4.0, 4.0) == pytest.approx(7.0, abs=0.01)
    assert screen(2.0, 0.5) == pytest.approx(2.0, abs=0.01)


class Flash(BaseAVModule):
    """*level* until *until*, then black."""

    frag_shader_path = str(Path(__file__).with_name("field.frag"))

    def __init__(self, width: int, height: int, level: float, until: float) -> None:
        super().__init__(BaseAVParams(**size(width, height)))
        self.level, self.until = level, until

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_level": self.level if t < self.until - 1e-6 else 0.0, "u_ramp": 0}


@pytest.mark.parametrize("strength", [0.6, 0.9, 1.0])
def test_feedback_fades_per_second_not_per_frame(strength: float) -> None:
    def after(seconds: float, fps: int, level: float) -> float:
        build = lambda w, h: Flash(w, h, level, 0.2).to(FeedbackModule, feedback_strength=strength)  # noqa: E731
        # A frame stands for the time before it, so both runs end after the same 1/60 s steps.
        return float(render(build, 16, 8, count=round(seconds * fps) + fps // 30, fps=fps)[4, 8, 0])

    for level in (0.05, 3.0):
        for seconds in (0.1, 0.3):
            assert after(seconds, 30, level) == pytest.approx(after(seconds, 60, level), rel=0.03, abs=0.002)


def test_feedback_trails_reach_true_black() -> None:
    build = lambda w, h: Flash(w, h, 1.0, 0.1).to(FeedbackModule, feedback_strength=0.9)  # noqa: E731
    assert render(build, 16, 8, count=30)[..., :3].max() > 0.001
    assert render(build, 16, 8, count=150)[..., :3].max() == 0.0


def test_polka_dots_are_drawn_over_an_input() -> None:
    over = render(lambda w, h: lines(w, h).to(PolkaDotsModule))
    alone = render(lambda w, h: PolkaDotsModule(PolkaDotsParams(**size(w, h))))
    source = render(lines)
    dot = alone[..., 3] > 0.99
    assert np.allclose(over[dot], alone[dot], atol=0.01)
    assert np.allclose(over[alone[..., 3] == 0], source[alone[..., 3] == 0], atol=0.01)


def test_shadertoy_takes_only_the_uniforms_it_wants(tmp_path: Path) -> None:
    shader = tmp_path / "plain.frag"
    shader.write_text("#version 330 core\nout vec4 colour;\nvoid main() { colour = vec4(0.5); }\n")
    patch = tmp_path / "patch.py"
    patch.write_text(
        "from oblique import ObliquePatch\n"
        "from oblique.modules.utility.shadertoy_importer import ShadertoyModule, ShadertoyParams\n\n\n"
        "def oblique_patch(width, height):\n"
        f"    toy = ShadertoyModule(ShadertoyParams(width=width, height=height, frag_shader_path={str(shader)!r}))\n"
        "    return ObliquePatch(tick_callback=lambda t: toy)\n"
    )
    report = check_patch(patch=str(patch), width=64, height=36, duration=0.5)
    assert [f.code for f in report.findings if f.code.startswith("UNIFORM")] == []


# -- chains in oblique check ----------------------------------------------------

_CHAINS = {
    "linear.mix(linear).finish()": (
        "noise().to(TransformModule).mix(cube().to(FeedbackModule)).finish()",
        set(),
    ),
    "display.to(Transform)": ("dots().to(TransformModule).to(LevelModule)", set()),
    "linear.to(Transform)": ("cube().to(TransformModule)", {"NOT_FINISHED"}),
    "display.mix(linear).finish()": ("dots().to(BlurModule).mix(cube()).finish()", {"DOUBLE_FINISH"}),
}


@pytest.mark.extended
@pytest.mark.parametrize("chain", sorted(_CHAINS))
def test_check_follows_pass_through_modules(chain: str, tmp_path: Path) -> None:
    expression, expected = _CHAINS[chain]
    patch = tmp_path / "patch.py"
    patch.write_text(
        "from oblique import ObliquePatch\n"
        "from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams\n"
        "from oblique.modules.effects.blur_module import BlurModule\n"
        "from oblique.modules.effects.feedback import FeedbackModule\n"
        "from oblique.modules.effects.level_module import LevelModule\n"
        "from oblique.modules.effects.polka_dots import PolkaDotsModule, PolkaDotsParams\n"
        "from oblique.modules.generative.rotating_cube import RotatingCube, RotatingCubeParams\n"
        "from oblique.modules.utility.transform import TransformModule\n\n\n"
        "def oblique_patch(width, height):\n"
        "    size = dict(width=width, height=height)\n"
        "    noise = lambda: VisualNoiseModule(VisualNoiseParams(intensity=0.2, **size))\n"
        "    cube = lambda: RotatingCube(RotatingCubeParams(cube_size=0.4, **size))\n"
        "    dots = lambda: PolkaDotsModule(PolkaDotsParams(**size))\n"
        f"    root = {expression}\n"
        "    return ObliquePatch(tick_callback=lambda t: root)\n"
    )
    report = check_patch(patch=str(patch), width=160, height=90, duration=0.5)
    codes = {f.code for f in report.findings}
    assert codes & {"NOT_FINISHED", "DOUBLE_FINISH", "UNIFORM_EXTRA", "UNIFORM_MISSING"} == expected


def test_experimental_modules_are_listed_only_with_all(monkeypatch) -> None:
    from oblique.core import registry

    specs = discover_modules()
    specs["Odd"] = registry.ModuleSpec("Odd", "effects", "Odd.", ["experimental"], [], [], [], "low", "", "x.Odd")
    monkeypatch.setattr(registry, "discover_modules", lambda: specs)
    monkeypatch.setattr(registry, "get_registry", lambda: specs)

    assert "Odd" not in [m.name for m in list_modules().modules]
    assert "Odd" in [m.name for m in list_modules(all=True).modules]
    assert [m.name for m in search_modules(tags=["experimental"])] == ["Odd", "ProtoplasmModule"]
