"""A pattern that grows by itself, by one chemical rule, wherever it is planted."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core import profiler
from oblique.core.frame import current_frame, frame_serial, unframed_context
from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import render_to_texture, target_pool
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamStr,
    ParamTexture,
    Uniforms,
)

_GROW_SHADER = "modules/generative/shaders/growth-step.frag"
_MAX_STEPS = 90  # in one frame, however long it was
# Feed and kill rates of the Gray-Scott reaction, as Morphogen used them
RULES: dict[str, tuple[float, float]] = {
    "dividing": (0.0367, 0.0649),
    "folds": (0.0370, 0.0600),
    "healing": (0.0290, 0.0570),
    "pores": (0.0390, 0.0580),
    "starving": (0.0200, 0.0700),
}


@dataclass
class GrowthParams(BaseAVParams):
    """Parameters of the growth."""

    seed_texture: ParamTexture | None = field(
        default=None,
        metadata={"description": "Where it is bright, tissue is planted, in every frame. One spot when not given."},
    )
    wound_texture: ParamTexture | None = field(
        default=None, metadata={"description": "Where it is bright, tissue is taken away, and grows in again after."}
    )
    rule: ParamStr = field(
        default="dividing",
        metadata={
            "enum_values": list(RULES),
            "description": "dividing: cells that split. folds: a maze. healing: closes fast. pores: a skin with "
            "holes. starving: dies away. A change of rule spreads over a second or so.",
        },
    )
    speed: ParamFloat = param(14.0, min=0.0, max=40.0, doc="Steps of the reaction in a sixtieth of a second.")
    rows: ParamInt = param(
        360, min=90, max=1080, doc="Rows it is computed on. A cell is about 12 across, so this sets how fine it is."
    )
    young: ParamFloat = param(0.0, min=0.0, max=1.0, doc="0 shows the tissue, 1 only where it is growing.")
    intensity: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Brightness in linear light.")


class GrowthUniforms(Uniforms, total=True):
    u_state: moderngl.Texture
    u_young: float
    u_intensity: float


@oblique_module(
    category="generative",
    description="Tissue that divides, folds, heals or starves by one chemical rule, planted and cut by pictures.",
    tags=["organic", "growth", "evolving", "generator"],
    cost_hint="high",
    output="linear",
    example='GrowthModule(GrowthParams(width=width, height=height, rule="folds", seed_texture=ring))'
    ".to(ReliefModule, ground=0.0).finish()",
)
class GrowthModule(BaseAVModule[GrowthParams, GrowthUniforms]):
    """The Gray-Scott reaction. It has a memory: a look at a late moment needs a run up to it.

    Brightness is the thickness of the tissue, with soft flanks, so :class:`ReliefModule` can light it.
    """

    metadata = {"name": "GrowthModule", "description": "Growth.", "parameters": GrowthParams.__annotations__}
    frag_shader_path = "modules/generative/shaders/growth.frag"

    def __init__(self, params: GrowthParams) -> None:
        if isinstance(params.rule, str):
            _rates(params.rule)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "show"
        self._latest = 0
        self._size: tuple[int, int] | None = None
        self._owed = 0.0
        self._now: tuple[float, float] | None = None  # feed and kill
        self._state: moderngl.Texture | None = None
        self._nothing: moderngl.Texture | None = None

    def release_history(self) -> None:
        super().release_history()
        self._size, self._state, self._now = None, None, None

    def _render(self, ctx, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        self._state = self._grow(ctx, width, height, t)
        return super()._render(ctx, width, height, t, moderngl.LINEAR)

    def _grow(self, ctx, width: int, height: int, t: float) -> moderngl.Texture:
        rows = min(max(round(self.value("rows")), 32), 1080)
        size = (max(1, round(rows * width / max(1, height))), rows)
        fresh = size != self._size
        if fresh and self._size is not None:
            for index in (0, 1):
                target_pool().release_persistent(self.uid, f"tissue:{index}", *self._size)
        self._size = size
        frame = current_frame() if frame_serial() is not None else unframed_context()
        dt = min(max(frame.dt, 0.0), 0.1)

        goal = _rates(self._resolve_param(self.params.rule))
        if self._now is None:
            self._now = goal
        near = min(dt / 0.4, 1.0)
        self._now = tuple(a + (b - a) * near for a, b in zip(self._now, goal))  # type: ignore[assignment]
        self._owed = min(self._owed + max(self.value("speed"), 0.0) * dt * 60.0, _MAX_STEPS)
        steps = max(int(self._owed), 1 if fresh else 0)
        self._owed = max(self._owed - steps, 0.0)

        seed, wound = (
            self._black() if value is None else self._resolve_texture_param(value, ctx, *size, t, moderngl.LINEAR)
            for value in (self.params.seed_texture, self.params.wound_texture)
        )
        uniforms = {
            "u_resolution": size,
            "u_rates": self._now,
            "u_seed_texture": seed,
            "u_wound_texture": wound,
            "u_spot": self.params.seed_texture is None,
        }
        for step in range(steps):
            uniforms["u_state"] = self._buffer(size, self._latest)
            uniforms["u_reset"] = fresh and step == 0
            uniforms["u_first"] = step == 0
            self._latest = 1 - self._latest
            with profiler.gpu(type(self).__name__, self.uid, "grow", *size):
                render_to_texture(
                    self,
                    *size,
                    _GROW_SHADER,
                    uniforms,
                    moderngl.LINEAR,
                    slot=f"tissue:{self._latest}",
                    fmt="rgba32f",
                )
        return self._buffer(size, self._latest)

    def _buffer(self, size: tuple[int, int], index: int) -> moderngl.Texture:
        pool = target_pool()
        return pool.acquire_persistent(self.uid, f"tissue:{index}", *size, "rgba32f", moderngl.LINEAR).texture

    def _black(self) -> moderngl.Texture:
        if self._nothing is None:
            self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
        return self._nothing

    def prepare_uniforms(self, t: float) -> GrowthUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            "u_state": self._state,
            "u_young": min(max(self.value("young"), 0.0), 1.0),
            "u_intensity": max(self.value("intensity"), 0.0),
        }


def _rates(rule: str) -> tuple[float, float]:
    if rule not in RULES:
        raise ValueError(f"Unknown rule '{rule}'. Use one of: {', '.join(RULES)}.")
    return RULES[rule]
