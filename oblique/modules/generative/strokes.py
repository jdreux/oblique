"""Any number of lines and soft bodies, each placed by the patch, drawn in one pass."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import moderngl
import numpy as np

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamBool,
    ParamFloat,
    Uniforms,
)

Strokes = Sequence[Sequence[float]] | np.ndarray
_MAX_STROKES = 8192


@dataclass
class StrokesParams(BaseAVParams):
    """Parameters of the strokes. Lengths are frame heights, measured from the middle of the frame."""

    strokes: Strokes | Callable[[], Strokes] = field(
        metadata={
            "description": "One row per stroke: x0, y0, x1, y1, width_px, light. In 3D: x0, y0, z0, x1, y1, z1, "
            "width_px, light, with y up and z towards the viewer. A stroke whose ends meet is a dot. "
            "A function is asked in every frame."
        }
    )
    softness: ParamFloat = param(
        0.0, min=0.0, max=1.0, doc="How much of the width falls off softly: 0 is a clean line, 1 a glow."
    )
    add: ParamBool = param(
        False, min=0, max=1, doc="Strokes that cross add up. Otherwise the brightest shows, so corners stay even."
    )
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness of all strokes in linear light.")
    distance: ParamFloat = param(
        0.0, min=0.0, max=20.0, doc="From the camera to the middle of the figure. 0 is flat, without perspective."
    )
    orbit: ParamFloat = param(0.0, min=-360.0, max=360.0, unit="deg", doc="Turn about the upright axis.")
    tilt: ParamFloat = param(0.0, min=-90.0, max=90.0, unit="deg", doc="How far the camera looks from above.")
    lens: ParamFloat = param(1.2, min=0.2, max=6.0, doc="Focal length: low is wide and dramatic, high is flat.")
    haze: ParamFloat = param(0.0, min=0.0, max=4.0, doc="How fast light is lost with depth behind the nearest part.")
    center: tuple[ParamFloat, ParamFloat] = param(
        (0.0, 0.0), min=-2.0, max=2.0, doc="Where the middle of the figure sits in the frame, right and up."
    )


class StrokesUniforms(Uniforms, total=True):
    u_strokes: moderngl.Texture
    u_softness: float
    u_intensity: float
    u_distance: float
    u_angles: tuple[float, float]
    u_lens: float
    u_haze: float
    u_nearest: float
    u_center: tuple[float, float]


@oblique_module(
    category="generative",
    description="Lines, wireframes and soft bodies from a list, flat or in perspective, in one pass.",
    tags=["geometric", "generator", "clean", "3d"],
    cost_hint="low",
    output="linear",
    example="# a square seen in perspective\n"
    "corners = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]\n"
    "StrokesModule(StrokesParams(width=width, height=height, distance=4.0, tilt=20.0,\n"
    "    strokes=[(*corners[i - 1], *corners[i], 3.0, 1.0) for i in range(4)])).finish()",
)
class StrokesModule(BaseAVModule[StrokesParams, StrokesUniforms]):
    """Draws up to 8192 strokes. Widths are pixels of a frame 900 high, in 3D at the middle of the figure.

    With ``softness=1`` and ``add=True`` wide dots are soft fields that melt into each other: cut them
    with :class:`MatteModule` for bodies that divide and fuse.
    """

    metadata = {"name": "StrokesModule", "description": "Placed strokes.", "parameters": StrokesParams.__annotations__}
    frag_shader_path = "modules/generative/shaders/strokes.frag"

    def __init__(self, params: StrokesParams) -> None:
        if not callable(params.strokes):
            stroke_table(params.strokes)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "strokes"

    def prepare_uniforms(self, t: float) -> StrokesUniforms:
        strokes = self.params.strokes
        table = stroke_table(strokes() if callable(strokes) else strokes)
        count = len(table)
        rows = 64
        while rows < count:
            rows *= 2
        texture = target_pool().acquire_persistent(self.uid, "strokes", 2, rows, "rgba32f", moderngl.NEAREST).texture
        if count:
            texture.write(table.tobytes(), viewport=(0, 0, 2, count))
        self.texture_pass.instances = count
        self.texture_pass.brightest = not self.value("add")

        reach = float(np.sqrt((table.reshape(-1, 4)[:, :3] ** 2).sum(axis=1).max())) if count else 0.0
        distance = max(self.value("distance"), 0.0)
        return {
            "u_resolution": self._resolve_resolution(),
            "u_strokes": texture,
            "u_softness": min(max(self.value("softness"), 0.0), 1.0),
            "u_intensity": max(self.value("intensity"), 0.0),
            "u_distance": distance,
            "u_angles": (math.radians(self.value("orbit")), math.radians(self.value("tilt"))),
            "u_lens": max(self.value("lens"), 0.01),
            "u_haze": max(self.value("haze"), 0.0),
            "u_nearest": distance - reach,
            "u_center": self.value("center"),
        }


def stroke_table(strokes: Strokes) -> np.ndarray:
    """*strokes* as ``(n, 8)`` float32: x0, y0, z0, width, x1, y1, z1, light."""
    if len(strokes) == 0:
        return np.zeros((0, 8), dtype=np.float32)
    rows: Any = np.asarray(strokes, dtype=np.float32)
    if rows.ndim != 2 or rows.shape[1] not in (6, 8):
        raise ValueError(
            "Every stroke is x0, y0, x1, y1, width_px, light, or in 3D x0, y0, z0, x1, y1, z1, width_px, light; "
            f"got an array of shape {rows.shape}."
        )
    if len(rows) > _MAX_STROKES:
        raise ValueError(f"StrokesModule draws at most {_MAX_STROKES} strokes, got {len(rows)}.")
    table = np.zeros((len(rows), 8), dtype=np.float32)
    if rows.shape[1] == 6:
        table[:, [0, 1, 4, 5, 3, 7]] = rows
    else:
        table[:, [0, 1, 2, 4, 5, 6, 3, 7]] = rows
    return table
