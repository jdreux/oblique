"""Sources and rendering for the tests of FlowField, Displace and Echo."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.core.headless_renderer import HeadlessRenderer
from oblique.core.targets import read_pixels


class Disc(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("motion_source.frag"))

    def __init__(self, width: int, height: int, color=(1.0, 1.0, 1.0), center=(0.0, 0.0), radius=0.08) -> None:
        super().__init__(BaseAVParams(width=width, height=height))
        self.color, self.center, self.radius = color, center, radius

    def prepare_uniforms(self, t: float) -> dict:
        color = self.color(t) if callable(self.color) else self.color
        return {
            "u_resolution": self._resolve_resolution(),
            "u_color": color,
            "u_center": self.center,
            "u_radius": self.radius,
        }


def render(
    build: Callable[[int, int], BaseAVModule],
    width: int,
    height: int,
    times: list[float],
    fps: float = 30,
    audio: str = "patch",
    patch: Callable[[int, int], ObliquePatch] | None = None,
) -> list[np.ndarray]:
    """The linear float frames, ``(H, W, 4)`` top row first, at *times* of a run at *fps* from 0."""

    def factory(w: int, h: int) -> ObliquePatch:
        module = build(w, h)
        return ObliquePatch(tick_callback=lambda t: module)

    wanted = [round(t * fps) for t in times]
    found: dict[int, np.ndarray] = {}
    with HeadlessRenderer(patch or factory, width, height, audio=audio) as renderer:
        renderer._new_run(fps)
        for i in range(max(wanted) + 1):
            result = renderer.step(i / fps)
            if i in wanted:
                found[i] = read_pixels(result.texture)[::-1].copy()
    return [found[i] for i in wanted]


def centroid(frame: np.ndarray) -> tuple[float, float]:
    """The centre of the light in *frame*, in frame heights right of and above the middle."""
    light = frame[..., :3].sum(axis=2)
    height, width = light.shape
    y, x = np.mgrid[0:height, 0:width] + 0.5
    total = light.sum()
    return float(((x - width / 2) * light).sum() / total / height), float(
        ((height / 2 - y) * light).sum() / total / height
    )
