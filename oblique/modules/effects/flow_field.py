"""Dye carried along a velocity field: silky trails from any source."""

from __future__ import annotations

import math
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
    ParamTexture,
    Uniforms,
)

_SIM_SHADER = "modules/effects/shaders/flow-field-sim.frag"
# Rows of the dye buffer at sim_scale 1, whatever the size of the frame, so that the filaments are as fine
# and travel the same at every size
_SIM_HEIGHT = 900
_STEP = 1.0 / 60.0  # longest step of the dye, so that slower frame rates take several and look the same
_MAX_DT = 0.1  # seconds; a stalled live frame must not fling the dye across the frame


@dataclass
class FlowFieldParams(BaseAVParams):
    """Parameters of the flow.

    The velocity texture gives a velocity in its red and green channels, in frame heights per second:
    red is rightwards, green is upwards, and negative values go the other way (so it needs a float
    format to flow left or down). ``flow`` multiplies it.
    """

    source: ParamTexture | None = field(
        default=None, metadata={"description": "Linear light that injects dye. Without it the frame stays black."}
    )
    velocity: ParamTexture | None = field(
        default=None,
        metadata={
            "description": "RG is velocity in frame heights per second, +x right, +y up. Curl noise when not given."
        },
    )
    flow: ParamFloat = param(1.0, min=0.0, max=8.0, doc="Speed of the flow. 0 holds the dye still.")
    curl_scale: ParamFloat = param(1.0, min=0.25, max=4.0, doc="Size of the curl noise's swirls; higher is smaller.")
    decay: ParamFloat = param(0.7, min=0.0, max=10.0, unit="1/s", doc="Rate at which trails fade.")
    inject: ParamFloat = param(
        8.0, min=0.0, max=60.0, unit="1/s", doc="Rate at which dye takes up the source. It never piles up."
    )
    sim_scale: ParamFloat = param(
        0.6, min=0.25, max=1.0, doc="Height of the dye buffer as a share of 900 rows. Smaller is softer and cheaper."
    )


class FlowFieldUniforms(Uniforms, total=True):
    u_dye: moderngl.Texture


@dataclass
class _Dye:
    """Which of the two buffers of one size holds the dye."""

    latest: int = 0
    used: int = 0  # frame index
    fresh: bool = True  # nothing drawn into it yet


@oblique_module(
    category="effects",
    description="Carries the source's light along a swirling flow, leaving fine silky trails. Linear; use finish().",
    tags=["flow", "trails", "fluid", "evolving"],
    cost_hint="medium",
    output="linear",
    example="source.to(FlowFieldModule, flow=1.0, decay=0.9).finish()",
)
class FlowFieldModule(BaseAVModule[FlowFieldParams, FlowFieldUniforms]):
    """Advects dye, injected by ``source``, through ``velocity`` or built-in curl noise.

    The output is the dye: the source shows because it keeps feeding it. The inputs are drawn at
    the size of the dye buffer. A frame longer than 1/60 s is simulated in several steps, so 30 and
    60 frames a second look alike.
    """

    metadata = {
        "name": "FlowFieldModule",
        "description": "Dye in a flow field.",
        "parameters": FlowFieldParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/flow-field.frag"
    expects_linear = True

    def __init__(self, params: FlowFieldParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "show"
        self._dyes: dict[tuple[int, int], _Dye] = {}
        self._dye: moderngl.Texture | None = None  # of the frame being drawn
        self._nothing: moderngl.Texture | None = None

    def release_history(self) -> None:
        super().release_history()
        self._dyes.clear()
        self._dye = None

    def _render(self, ctx, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        self._dye = self._simulate(ctx, width, height, t)
        return super()._render(ctx, width, height, t, moderngl.LINEAR)

    def _simulate(self, ctx, width: int, height: int, t: float) -> moderngl.Texture:
        rows = max(1, round(_SIM_HEIGHT * min(max(self.value("sim_scale"), 0.05), 1.0)))
        size = (max(1, round(rows * width / max(1, height))), rows)
        dye = self._dyes_of(size)

        source, velocity = (
            None if value is None else self._resolve_texture_param(value, ctx, *size, t, moderngl.LINEAR)
            for value in (self.params.source, self.params.velocity)
        )
        frame = current_frame() if frame_serial() is not None else unframed_context()
        # The first step is one step at any frame rate, or a slower run would start ahead
        dt = _STEP if dye.fresh else min(max(frame.dt, 0.0), _MAX_DT)
        dye.fresh = False
        steps = max(1, math.ceil(dt / _STEP - 0.01))
        uniforms = {
            "u_resolution": size,
            "u_source": source if source is not None else self._black(),
            "u_velocity": velocity if velocity is not None else self._black(),
            "u_has_source": source is not None,
            "u_has_velocity": velocity is not None,
            "u_dt": dt / steps,
            "u_flow": self.value("flow"),
            "u_curl_scale": self.value("curl_scale"),
            "u_decay": max(self.value("decay"), 0.0),
            "u_inject": max(self.value("inject"), 0.0),
        }
        for step in range(steps):
            previous = self._buffer(size, dye.latest)
            uniforms["u_previous"] = previous
            uniforms["u_time"] = t - dt * (steps - 1 - step) / steps
            dye.latest = 1 - dye.latest
            with profiler.gpu(type(self).__name__, self.uid, "flow", *size):
                drawn = render_to_texture(
                    self,
                    *size,
                    _SIM_SHADER,
                    uniforms,
                    moderngl.LINEAR,
                    slot=f"flow:{dye.latest}",
                    fmt=self.texture_format,
                )
        return drawn

    def _buffer(self, size: tuple[int, int], index: int) -> moderngl.Texture:
        return (
            target_pool()
            .acquire_persistent(self.uid, f"flow:{index}", *size, self.texture_format, moderngl.LINEAR)
            .texture
        )

    def _dyes_of(self, size: tuple[int, int]) -> _Dye:
        for other, dye in list(self._dyes.items()):  # sizes that are no longer drawn
            if other != size and dye.used < self._frame_index - 1:
                del self._dyes[other]
                for index in (0, 1):
                    target_pool().release_persistent(self.uid, f"flow:{index}", *other)
        dye = self._dyes.setdefault(size, _Dye())
        dye.used = self._frame_index
        return dye

    def _black(self) -> moderngl.Texture:
        if self._nothing is None:
            self._nothing = target_pool().upload(self.uid, 1, 1, bytes(4))
        return self._nothing

    def prepare_uniforms(self, t: float) -> FlowFieldUniforms:
        return {"u_resolution": self._resolve_resolution(), "u_dye": self._dye}
