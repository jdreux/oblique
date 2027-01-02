"""Half-float targets must not let a feedback trail drift from what full floats draw."""

from __future__ import annotations

import numpy as np

from oblique.core.headless_renderer import HeadlessRenderer
from oblique.modules.core.base_av_module import BaseAVModule
from oblique.testing import golden

SIZE = (64, 36)
FRAMES = 1800
EVERY = 100


def run(fmt: str, monkeypatch) -> list[np.ndarray]:
    monkeypatch.setattr(BaseAVModule, "texture_format", fmt)
    frames = []
    with HeadlessRenderer(golden.load_reference("ref_feedback")(*SIZE), *SIZE) as renderer:
        for index in range(FRAMES):
            pixels = renderer.render_frame(index / 60)
            if index % EVERY == EVERY - 1:
                frames.append(np.round(np.clip(pixels[..., :3], 0.0, 1.0) * 255).astype(np.uint8))
    return frames


def test_a_long_feedback_run_matches_the_one_at_32_bits(gpu, monkeypatch) -> None:
    half, full = run("rgba16f", monkeypatch), run("rgba32f", monkeypatch)

    assert len(half) == len(full) == FRAMES // EVERY
    assert all(frame.any() for frame in full)
    for a, b in zip(half, full, strict=True):
        assert golden.diff(a, b).matches, golden.diff(a, b)
