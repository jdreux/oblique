"""Delayed copies of a picture, from a ring of earlier frames."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import moderngl

from oblique.core import profiler
from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.core.renderer import render_fullscreen_quad, target_pool
from oblique.core.targets import Target
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamTexture,
    Uniforms,
)

_STORE_SHADER = "modules/effects/shaders/echo-store.frag"
_MAX_TAPS = 8
_FULL_HEIGHT = 1080  # rows of a stored copy at sim_scale 1; a smaller frame is stored as it is
_SLOTS = 64  # frames the ring holds, whatever the interval
_MAX_RATE = 60.0  # slots per second
_EPSILON = 0.002  # seconds, which forgives the rounding of frame times
_MAX_GAP = 0.1  # seconds past a slot's step after which it no longer stands for a time


@dataclass
class EchoParams(BaseAVParams):
    """Parameters of the echo."""

    input_texture: ParamTexture = field(metadata={"description": "The picture to echo."})
    taps: ParamInt = param(4, min=2, max=_MAX_TAPS, doc="Copies, counting the undelayed one.")
    interval: ParamFloat = param(0.25, min=0.02, max=1.0, unit="s", doc="Delay between one copy and the next.")
    decay: ParamFloat = param(0.6, min=0.0, max=1.0, doc="Brightness of each copy relative to the one before.")
    zoom: ParamFloat = param(1.0, min=0.5, max=2.0, doc="Size of each copy relative to the one before.")
    rotate: ParamFloat = param(0.0, min=-180.0, max=180.0, unit="deg", doc="Turn of each copy, anticlockwise.")
    hue_shift: ParamFloat = param(0.0, min=-1.0, max=1.0, doc="Turn of the colour of each copy. 1 is a full circle.")
    sim_scale: ParamFloat = param(
        0.5, min=0.25, max=1.0, doc="Height of the 64 stored copies, at most this share of 1080 rows. Limits memory."
    )


class EchoUniforms(Uniforms, total=True):
    u_input_texture: moderngl.Texture


@dataclass
class _Ring:
    """The stored frames of one size. ``times[i]`` is when slot ``i`` was begun, ``None`` if it is empty."""

    slots: list[Target]
    times: list[float | None] = field(default_factory=lambda: [None] * _SLOTS)
    last: int = -1  # the slot begun last
    used: int = 0  # frame index


@oblique_module(
    category="effects",
    description="Shows delayed copies of its input, each dimmer and optionally zoomed, turned and recoloured.",
    tags=["echo", "trails", "rhythmic", "feedback"],
    cost_hint="medium",
    output="linear",
    example="source.to(EchoModule, taps=4, interval=0.25, zoom=1.08).finish()",
)
class EchoModule(BaseAVModule[EchoParams, EchoUniforms]):
    """Copy *k* is the input of ``k * interval`` seconds ago; a pixel shows the brightest copy.

    The ring holds 64 frames, at most ``sim_scale`` times 1080 rows high and never larger than the
    frame (253 MB at 1080p and 0.5), and is made once. It stores up to 60 frames a second, and
    fewer when ``(taps - 1) * interval`` is over a second, so long echoes move in coarser steps.
    Frames that share a step keep the brightest of each pixel, so a flash is never lost.
    """

    metadata = {"name": "EchoModule", "description": "Delayed copies.", "parameters": EchoParams.__annotations__}
    frag_shader_path = "modules/effects/shaders/echo.frag"
    expects_linear = True

    def __init__(self, params: EchoParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "echo"
        self._rings: dict[tuple[int, int], _Ring] = {}
        self._nothing: moderngl.Texture | None = None
        self._copies: dict = {}  # uniforms of the copies, for the frame being drawn

    def release_history(self) -> None:
        super().release_history()
        self._rings.clear()
        self._copies = {}

    def _render(self, ctx, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        source = self._resolve_texture_param(self.params.input_texture, ctx, width, height, t, moderngl.LINEAR)
        self._copies = {"u_input_texture": source, **self._record_and_read(ctx, source, width, height, t)}
        return super()._render(ctx, width, height, t, moderngl.LINEAR)

    def _record_and_read(self, ctx, source: moderngl.Texture, width: int, height: int, t: float) -> dict:
        taps = min(max(round(self.value("taps")), 2), _MAX_TAPS)
        interval = max(self.value("interval"), 0.001)
        rate = min(_MAX_RATE, (_SLOTS - 2) / ((taps - 1) * interval))
        ring = self._ring(width, height)
        self._store(ctx, ring, source, t, 1.0 / rate)

        decay = min(max(self.value("decay"), 0.0), 1.0)
        uniforms: dict = {}
        weights = [0.0] * (_MAX_TAPS - 1)
        for k in range(1, _MAX_TAPS):
            slot = _slot_at(ring.times, t - k * interval, 1.0 / rate) if k < taps else None
            if slot is not None:
                weights[k - 1] = decay**k
            uniforms[f"u_tap{k}"] = ring.slots[slot].texture if slot is not None else self._black()
        uniforms["u_weights"] = weights
        return uniforms

    def _ring(self, width: int, height: int) -> _Ring:
        scale = min(max(self.value("sim_scale"), 0.05), 1.0)
        stored = min(height, max(1, round(_FULL_HEIGHT * scale)))
        size = (max(1, round(width * stored / max(1, height))), stored)
        for other, ring in list(self._rings.items()):  # sizes that are no longer drawn
            if other != size and ring.used < self._frame_index - 1:
                self._release(other)
        ring = self._rings.get(size)
        if ring is None:
            pool = target_pool()
            slots = [
                pool.acquire_persistent(self.uid, f"echo{i}", *size, self.texture_format, moderngl.LINEAR)
                for i in range(_SLOTS)
            ]
            ring = self._rings[size] = _Ring(slots)
        ring.used = self._frame_index
        return ring

    def _release(self, size: tuple[int, int]) -> None:
        del self._rings[size]
        for i in range(_SLOTS):
            target_pool().release_persistent(self.uid, f"echo{i}", *size)

    def _store(self, ctx, ring: _Ring, source: moderngl.Texture, t: float, step: float) -> None:
        """Put *source* in a new slot, or add it to the last one while that is younger than *step*."""
        begun = ring.times[ring.last] if ring.last >= 0 else None
        if begun is not None and t < begun - _EPSILON:  # time went back: what is stored is in the future
            ring.times = [None] * _SLOTS
            begun = None
        fresh = begun is None or t - begun >= step - _EPSILON
        if fresh:
            ring.last = (ring.last + 1) % _SLOTS
            ring.times[ring.last] = t

        target = ring.slots[ring.last]
        reach = 0.5 if target.width < source.width else 0.0
        previous = ctx.fbo
        target.fbo.use()
        ctx.viewport = (0, 0, target.width, target.height)
        if fresh:
            target.fbo.clear(0.0, 0.0, 0.0, 0.0)
        ctx.enable(moderngl.BLEND)
        ctx.blend_equation = moderngl.MAX
        try:
            uniforms = {"u_source": source, "u_offset": (reach / target.width, reach / target.height)}
            with profiler.gpu(type(self).__name__, self.uid, "store", target.width, target.height):
                render_fullscreen_quad(ctx, _STORE_SHADER, uniforms, type(self).__name__)
        finally:
            ctx.blend_equation = moderngl.FUNC_ADD
            ctx.disable(moderngl.BLEND)
            if previous is not None:
                previous.use()

    def _black(self) -> moderngl.Texture:
        if self._nothing is None:
            self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
        return self._nothing

    def _no_copies(self) -> dict:
        """The uniforms of the copies before the module has been drawn."""
        taps = {f"u_tap{k}": None for k in range(1, _MAX_TAPS)}
        return {"u_input_texture": self.params.input_texture, **taps, "u_weights": [0.0] * (_MAX_TAPS - 1)}

    def prepare_uniforms(self, t: float) -> EchoUniforms:
        return {
            "u_resolution": self._resolve_resolution(),
            **(self._copies or self._no_copies()),
            "u_zoom": max(self.value("zoom"), 0.01),
            "u_rotate": math.radians(self.value("rotate")),
            "u_hue_shift": self.value("hue_shift"),
        }


def _slot_at(times: list[float | None], t: float, step: float) -> int | None:
    """The slot that was on screen at *t*: the last one begun by then, unless it is long past."""
    best = None
    for i, begun in enumerate(times):
        if begun is not None and begun <= t + _EPSILON and (best is None or begun > times[best]):
            best = i
    if best is None or t - times[best] > step + _MAX_GAP:
        return None
    return best
