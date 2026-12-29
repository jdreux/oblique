"""Golden frames: render the reference patches and compare them with stored images.

The reference patches live in ``tests/reference_patches/`` and the stored frames in
``tests/golden/<platform>/<name>_<frame>.png``, so this needs a source checkout.

Regenerate the stored frames after an intended change of the picture::

    python -m oblique.testing.golden --update [name]
"""

from __future__ import annotations

import argparse
import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from oblique.core.gl_context import create_headless_context
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.paths import package_root
from oblique.core.renderer import cleanup_last_good_cache, cleanup_shader_cache, cleanup_texture_cache

WIDTH = 320
HEIGHT = 180
FPS = 30
GOLDEN_FRAMES = (0, 15, 45)

# Shared golden tolerance, on a 0 to 255 scale.
MAX_MEAN_ABS = 1.5
PIXEL_THRESHOLD = 12
MAX_PCT_OVER = 0.5  # percent of pixels

_TESTS_DIR = package_root().parent / "tests"
PATCH_DIR = _TESTS_DIR / "reference_patches"
GOLDEN_ROOT = _TESTS_DIR / "golden"
# Raises on purpose, so it has no frames to compare or time.
FAULTY_PATCH = "ref_faulty"
# Watched by eye on a real display (see docs/mac-checks.md), so it has none either.
PAN_PATCH = "ref_pan"


@dataclass(frozen=True)
class GoldenDiff:
    """How far two frames are apart."""

    mean_abs: float  # mean absolute channel difference, 0 to 255
    pct_over: float  # percent of pixels with a channel differing by more than PIXEL_THRESHOLD

    @property
    def matches(self) -> bool:
        return self.mean_abs <= MAX_MEAN_ABS and self.pct_over < MAX_PCT_OVER


def diff(a: np.ndarray, b: np.ndarray) -> GoldenDiff:
    """Compare two ``(H, W, 3)`` uint8 frames of the same size."""
    if a.shape != b.shape:
        raise ValueError(f"Frames differ in shape: {a.shape} and {b.shape}.")
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return GoldenDiff(
        mean_abs=float(delta.mean()),
        pct_over=float((delta.max(axis=-1) > PIXEL_THRESHOLD).mean() * 100.0),
    )


def reference_names() -> list[str]:
    """The reference patches that are compared and timed: all but the two kept for checks by hand."""
    return sorted(path.stem for path in PATCH_DIR.glob("ref_*.py") if path.stem not in (FAULTY_PATCH, PAN_PATCH))


def load_reference(name: str) -> Callable[[int, int], ObliquePatch]:
    """Return the patch factory of a reference patch, freshly imported."""
    path = PATCH_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"oblique_reference_{name}", path)
    if spec is None or spec.loader is None or not path.is_file():
        raise ValueError(f"Unknown reference patch '{name}'. Choose from: {', '.join(reference_names())}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.oblique_patch


def render_reference(name: str) -> dict[int, np.ndarray]:
    """Render frames 0 to 45 of a reference patch in order and return the golden ones.

    Frames are ``(180, 320, 3)`` uint8 arrays. Each call starts from a new patch,
    a new GL context and empty renderer caches.
    """
    factory = load_reference(name)

    # Drop whatever an earlier render in this process left behind.
    cleanup_shader_cache()
    cleanup_last_good_cache()
    cleanup_texture_cache()

    frames: dict[int, np.ndarray] = {}
    with HeadlessRenderer(factory(WIDTH, HEIGHT), WIDTH, HEIGHT) as renderer:
        for index in range(max(GOLDEN_FRAMES) + 1):
            # Every frame is rendered, as feedback carries state from one to the next.
            pixels = renderer.render_frame(index / FPS)
            if index in GOLDEN_FRAMES:
                frames[index] = np.round(np.clip(pixels[..., :3], 0.0, 1.0) * 255).astype(np.uint8)
    return frames


def current_platform() -> str:
    """``llvmpipe`` on the software renderer, ``mac`` otherwise."""
    ctx = create_headless_context()
    try:
        return "llvmpipe" if "llvmpipe" in ctx.info["GL_RENDERER"].lower() else "mac"
    finally:
        ctx.release()


def golden_path(platform: str, name: str, frame: int) -> Path:
    return GOLDEN_ROOT / platform / f"{name}_{frame}.png"


def load_frame(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def update(names: list[str]) -> list[Path]:
    """Render *names* and store their golden frames for the current platform."""
    platform = current_platform()
    written: list[Path] = []
    for name in names:
        for frame, pixels in render_reference(name).items():
            path = golden_path(platform, name, frame)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(pixels).save(path, optimize=True)
            written.append(path)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m oblique.testing.golden", description="Manage golden frames.")
    parser.add_argument(
        "--update",
        nargs="?",
        const="",
        required=True,
        metavar="NAME",
        help="Regenerate the golden frames of one reference patch, or of all of them.",
    )
    args = parser.parse_args(argv)
    names = reference_names()
    if args.update:
        if args.update not in names:
            parser.error(f"unknown reference patch '{args.update}'. Choose from: {', '.join(names)}")
        names = [args.update]
    for path in update(names):
        print(path)


if __name__ == "__main__":
    main()
