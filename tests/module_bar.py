"""The module bar as one call, for the test of a new module::

assert_module_bar(lambda width, height: lines(width, height).to(BloomModule))
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core import renderer as gl
from oblique.core.errors import collect_warnings
from oblique.core.frame_analysis import analyze_frame
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.params import numeric_fields
from oblique.testing.golden import MAX_MEAN_ABS, MAX_PCT_OVER, diff
from oblique.toolkit.check import _uniform_findings

SIZE = (480, 270)
_LINES_SHADER = str(Path(__file__).parent / "reference_patches/ref_finish.frag")


class Lines(BaseAVModule):
    """A source for modules that take a texture: thin bright lines on black, in linear light."""

    frag_shader_path = _LINES_SHADER

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_resolution": self._resolve_resolution(), "u_time": t}


def lines(width: int, height: int) -> Lines:
    return Lines(BaseAVParams(width=width, height=height))


def frames(build: Callable[[int, int], BaseAVModule], width: int, height: int, count: int = 16) -> list[np.ndarray]:
    """Frames 0 to *count* - 1 at 30 fps of the module *build* makes, as ``(H, W, 3)`` uint8."""
    module = build(width, height)
    patch = ObliquePatch(tick_callback=lambda t: module)
    with HeadlessRenderer(patch, width, height) as renderer:
        return [
            np.round(np.clip(renderer.render_frame(i / 30)[..., :3], 0.0, 1.0) * 255).astype(np.uint8)
            for i in range(count)
        ]


def assert_module_bar(build: Callable[[int, int], BaseAVModule]) -> None:
    """Fail unless the module *build* returns declares its numbers, draws something, gives its shaders
    exactly the uniforms they use, and looks the same at 480x270 and at 960x540 scaled down."""
    module = build(*SIZE)
    for number in numeric_fields(type(module.params)):
        assert number.min is not None and number.max is not None and number.doc, f"{number.name}: use param()"

    was_on = gl.debug_mode()
    gl.set_debug_mode(True)
    try:
        with collect_warnings(isolated=True) as warnings, gl.record_draws() as draws:
            small = frames(build, *SIZE)[-1]
    finally:
        gl.set_debug_mode(was_on)
    name = type(module).__name__
    findings = [finding.message for finding in _uniform_findings(warnings, draws) if finding.message.startswith(name)]
    assert not findings, findings
    assert not analyze_frame(small.astype(np.float32) / 255.0)["is_blank"], f"{name} draws a blank frame"

    large = frames(build, 2 * SIZE[0], 2 * SIZE[1])[-1]
    result = diff(small, np.asarray(Image.fromarray(large).resize(SIZE, Image.Resampling.BOX)))
    assert result.mean_abs <= 3 * MAX_MEAN_ABS and result.pct_over < 3 * MAX_PCT_OVER, f"{name} by size: {result}"
