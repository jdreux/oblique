"""Umbra: luminous dye drawn through a flow field by the music."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    TexturePass,
    Uniforms,
)
from oblique.processing.audio_features import AudioFeatures

_FLOW_SHADER = "modules/audio_reactive/shaders/umbra-flow.frag"


def _blend(position: float) -> np.ndarray:
    """Weights of three neighbours for a position from 0 to 2."""
    return np.clip(1.0 - np.abs(np.arange(3) - position), 0.0, 1.0)


@dataclass
class UmbraParams(BaseAVParams):
    """Performance macros. ``audio`` supplies the music; every macro can be ridden by hand."""

    audio: AudioFeatures | None = field(
        default=None, metadata={"description": "Shared audio features. None renders a quiet idle state."}
    )
    scene: ParamFloat = field(
        default=-1.0,
        metadata={
            "min": -1.0,
            "max": 2.0,
            "description": "0 corona, 1 strata, 2 lattice, fractions blend. Below 0 follows the music.",
        },
    )
    shot: ParamFloat = field(
        default=-1.0,
        metadata={
            "min": -1.0,
            "max": 1.0,
            "description": "0 wide, 1 close (horizon, twin vortex). Below 0 alternates every 16 kicks.",
        },
    )
    intensity: ParamFloat = field(
        default=1.0, metadata={"min": 0.0, "max": 2.0, "description": "How much dye the music emits."}
    )
    flow: ParamFloat = field(default=1.0, metadata={"min": 0.0, "max": 3.0, "description": "Speed of the flow field."})
    trail: ParamFloat = field(
        default=1.0, metadata={"min": 0.2, "max": 3.0, "description": "How long dye hangs in the air."}
    )
    palette: ParamFloat = field(
        default=-1.0,
        metadata={
            "min": -1.0,
            "max": 2.0,
            "description": "0 ember, 1 ultraviolet, 2 bone, fractions blend. Below 0 each scene uses its own.",
        },
    )
    sim_height: ParamInt = field(
        default=1080, metadata={"description": "Maximum height of the flow simulation in pixels."}
    )


class UmbraUniforms(Uniforms, total=True):
    u_time: float
    u_flow_tex: TexturePass
    u_scene: tuple[float, float, float]
    u_palette: tuple[float, float, float]
    u_kick: float
    u_bass: float
    u_hat: float
    u_energy: float
    u_ring: float
    u_shot: float
    u_spectrum: list[float]


@oblique_module(
    category="audio_reactive",
    description="Luminous dye advected through a flow field, with three morphing emitter scenes.",
    tags=["audio-reactive", "feedback", "fluid", "evolving"],
    cost_hint="medium",
)
class UmbraModule(BaseAVModule[UmbraParams, UmbraUniforms]):
    """Feedback dye simulation plus a lit, graded render of it.

    The scenes only change where dye is emitted and how the field moves. The dye
    itself carries over, so scene changes melt into each other.
    """

    metadata = {
        "name": "UmbraModule",
        "description": "Luminous dye advected through an audio-driven flow field.",
        "parameters": UmbraParams.__annotations__,
    }
    frag_shader_path = "modules/audio_reactive/shaders/umbra.frag"

    def __init__(self, params: UmbraParams) -> None:
        super().__init__(params)
        import moderngl

        self._flow_pass = TexturePass(
            frag_shader_path=_FLOW_SHADER,
            ping_pong=True,
            name=f"umbra-flow:{id(self)}",
            filter=moderngl.LINEAR,
            inherit_parent_uniforms=False,
        )
        self._last_t: float | None = None
        self._clock = 0.0
        self._weights = np.array([0.0, 1.0, 0.0])
        self._drop_scene = 0
        self._drop_kick = 0
        self._shot = 0.0
        self._in_break = True

    def _scene_target(self, audio: AudioFeatures | None) -> np.ndarray:
        """Scene weights: from the macro, or from the music when the macro is below zero."""
        scene = self._resolve_param(self.params.scene)
        if scene < 0.0:
            groove = audio.groove if audio else 0.0
            if self._in_break and groove > 0.6:
                self._in_break = False
                self._drop_kick = audio.kick_count
            elif not self._in_break and groove < 0.15:
                self._in_break = True
                self._drop_scene = 2 - self._drop_scene  # next drop gets the other look
            scene = 1.0 if self._in_break else float(self._drop_scene)
        return _blend(scene)

    def prepare_uniforms(self, t: float) -> UmbraUniforms:
        dt = 1.0 / 60.0 if self._last_t is None else min(max(t - self._last_t, 0.0), 0.05)
        self._last_t = t
        audio = self.params.audio
        if audio is not None:
            audio.update(t)
        kick, bass, mid, hat, energy = (
            (audio.kick, audio.bass, audio.mid, audio.hat, audio.energy) if audio else (0.0, 0.2, 0.3, 0.0, 0.3)
        )
        spectrum = audio.spectrum.tolist() if audio else [0.2] * 64

        target = self._scene_target(audio)
        self._weights += (target - self._weights) * (1.0 - math.exp(-dt / 0.35))
        scene = tuple(float(w) for w in self._weights)

        palette = self._resolve_param(self.params.palette)
        colours = scene if palette < 0.0 else tuple(float(w) for w in _blend(palette))

        flow = self._resolve_param(self.params.flow)
        # Integrated clock: louder music moves the field faster without ever making it jump.
        self._clock += dt * flow * (0.35 + 1.1 * energy + 1.4 * kick)
        shot = self._resolve_param(self.params.shot)
        if shot < 0.0:
            phrase = (audio.kick_count - self._drop_kick) // 16 if audio else 0
            shot = 0.0 if self._in_break else float(phrase % 2)
        self._shot += (shot - self._shot) * (1.0 - math.exp(-dt / 0.45))
        ring = 0.50 + 0.80 * self._shot + 0.035 * bass + 0.05 * kick

        width, height = self._resolve_resolution()
        sim_h = min(height, self._resolve_param(self.params.sim_height))
        self._flow_pass.height = sim_h
        self._flow_pass.width = max(1, round(width * sim_h / max(1, height)))
        self._flow_pass.uniforms = {
            "u_dt": dt,
            "u_clock": self._clock,
            "u_reset": self._frame_index == 0,
            "u_scene": scene,
            "u_flow": flow,
            "u_trail": self._resolve_param(self.params.trail),
            "u_intensity": self._resolve_param(self.params.intensity),
            "u_kick": kick,
            "u_mid": mid,
            "u_hat": hat,
            "u_ring": ring,
            "u_shot": self._shot,
            "u_seed": float(audio.kick_count if audio else 0),
            "u_spectrum": spectrum,
        }
        return {
            "u_resolution": (width, height),
            "u_time": t,
            "u_flow_tex": self._flow_pass,
            "u_scene": scene,
            "u_palette": colours,
            "u_kick": kick,
            "u_bass": bass,
            "u_hat": hat,
            "u_energy": energy,
            "u_ring": ring,
            "u_shot": self._shot,
            "u_spectrum": spectrum,
        }
