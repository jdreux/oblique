"""Halo: one ring of light over black water, with someone standing before it.

    intro       the ring rises out of the water, cold and thin
    first drop  it catches fire; every kick drops into the water and spreads;
                then it sinks half way, and its reflection makes it whole
    breakdown   it turns edge on, until it is a single line of light, and the water goes still
    second drop it opens into three rings that turn inside each other, then line up
    outro       the light sinks back

Run it with ``oblique live projects.triptych.halo.patch --width 1920 --height 1080``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from oblique import AudioFeatures, ObliquePatch
from oblique.core.live_api import controls
from oblique.core.params import param
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, Uniforms
from oblique.processing.motion import Ease, smooth
from oblique.processing.score import Score
from projects.triptych.track import audio_input

TAU = 2 * math.pi


@dataclass
class HaloParams(BaseAVParams):
    """What a performer can lean on. Everything else follows the music."""

    score: Score = field(kw_only=True)
    light: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Light of the rings.")
    swell: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Height of the waves.")
    flare: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Length of the filaments on the ring.")
    mist: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Mist over the water.")
    turn: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Speed at which the rings turn.")


class HaloUniforms(Uniforms, total=True):
    u_time: float
    u_camera: tuple[float, float, float, float]
    u_zoom: float
    u_ring0: tuple[float, float, float, float]
    u_ring1: tuple[float, float, float, float]
    u_ring2: tuple[float, float, float, float]
    u_gain: tuple[float, float, float]
    u_height: float
    u_warmth: float
    u_flare: float
    u_arc: tuple[float, float, float, float]
    u_kicks0: tuple[float, float, float, float]
    u_kicks1: tuple[float, float, float, float]
    u_figure: tuple[float, float]


def _normal(yaw: float, tilt: float) -> tuple[float, float, float]:
    """The way a ring faces after a turn about the upright axis and a lean."""
    return math.sin(yaw) * math.cos(tilt), math.sin(tilt), math.cos(yaw) * math.cos(tilt)


class HaloModule(BaseAVModule[HaloParams, HaloUniforms]):
    """Rings of light over black water, staged by a :class:`Score`."""

    metadata = {"name": "HaloModule", "description": "Rings of light over black water.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "halo.frag")

    def __init__(self, params: HaloParams) -> None:
        super().__init__(params)
        self.rise = Ease(-3.4, 5.0)
        self.warmth = Ease(0.0, 0.5)
        self.edge = Ease(0.0, 1.6)  # 1 when the first ring stands edge on
        self.inner = Ease(0.0, 0.9)  # the two rings of the second drop
        self.still = Ease(0.55, 1.5)
        self.gain = Ease(0.0, 1.2)
        self.close = Ease(0.0, 5.0)
        self.low = Ease(0.0, 3.0)
        self.aligned = Ease(0.0, 1.1)
        self.spin = 0.0
        self.arc = -math.pi / 2

    def prepare_uniforms(self, t: float) -> HaloUniforms:
        s = self.params.score
        f, dt = s.f, s.dt
        kick = f.kick if s.drums else 0.0
        intro, over = s.drop == 0, s.drop >= 2 and not s.drums and s.since > 0.5
        rest = not s.drums and not intro and not over

        half_way = s.drums and s.drop == 1 and s.since > 10.0
        lined_up = s.drums and s.drop >= 2 and s.since > 12.0
        goal = -4.2 if over else 2.6 if intro else 0.0 if half_way else 3.9
        height = self.rise.to(goal, dt, 2.4 if over or half_way else 5.0 if intro else 1.5)
        aligned = self.aligned.to(1.0 if lined_up else 0.0, dt)
        warmth = self.warmth.to(1.0 if s.drums else 0.0, dt, 0.16 if s.drums else 1.3)
        edge = self.edge.to(1.0 if rest else 0.0, dt, 1.9 if rest else 0.7)
        inner = self.inner.to(1.0 if s.drums and s.drop >= 2 else 0.0, dt)
        still = self.still.to(1.0 if s.drums else 0.22 if rest else 0.5, dt)
        level = 0.75 + 0.5 * f.energy if s.drums else 0.55 + 0.75 * s.chord
        gain = self.gain.to(0.0 if over else level, dt, 1.6 if over else 0.10 if s.drums or t > 6 else 1.5)
        # Closer through the first drop, back out for the rings of the second
        near = 1.0 if half_way else 0.55 if rest or lined_up else 0.35 if s.drums else 0.0
        close = self.close.to(near, dt, 3.0)
        low = self.low.to(1.0 if rest else 0.0, dt)
        speed = self.value("turn")
        self.spin += dt * speed * (0.16 + 0.55 * inner + 0.5 * inner * kick)
        if s.drums:
            # The lit arc steps round the ring by a sixth of a turn a kick
            target = -math.pi / 2 + f.kick_count * TAU / 6
            self.arc += (target - self.arc) * (1.0 - math.exp(-dt / 0.09))
            if target - self.arc > TAU:
                self.arc += TAU * math.floor((target - self.arc) / TAU)

        # Edge on is a quarter turn; the lean keeps the line from standing quite upright
        # Turns are measured from the nearest half turn, so that lining up takes the short way
        free = 1.0 - smooth(aligned)

        def turned(angle: float) -> float:
            return free * (angle - math.pi * round(angle / math.pi)) if aligned > 0.01 else angle

        yaw = 0.5 * math.pi * smooth(edge * 1.02) + 0.22 * math.sin(0.21 * t) * (1 - edge)
        yaw += turned(inner * 0.9 * self.spin)
        lean = 0.10 * math.sin(0.13 * t) * (1 - edge)
        second = _normal(turned(-0.7 - self.spin * 1.35), free * 0.9 * math.sin(self.spin * 0.8))
        third = _normal(turned(1.3 + self.spin * 1.9), free * 1.2 * math.cos(self.spin * 0.6))
        radius = 3.05 + 0.10 * kick
        light = self.value("light")
        gain *= light
        burst = math.exp(-1.6 * s.since) if s.drums else 0.0  # the first kick of a drop
        pulse = 1.0 + 0.55 * kick + 0.7 * burst

        ages = [a if s.drums or a < 6 else 99.0 for a in s.kicks]
        zoom = 2.9 + 1.5 * close
        camera_z = 2.0 * close
        camera_y = 0.85 - 0.3 * low + 0.25 * inner
        # Aim so that the ring sits a little above the middle of the frame, over its reflection
        aim = 1.5 + 0.35 * self.edge.value - 1.0 * close * (1 - smooth(height / 3.0))
        pitch = math.atan2(aim - camera_y, 26.0 - camera_z)
        return {
            "u_resolution": self._resolve_resolution(),
            "u_time": t,
            "u_camera": (1.9 * math.sin(0.075 * t + 0.4), camera_y, camera_z, pitch),
            "u_zoom": zoom,
            "u_ring0": (radius, *_normal(yaw, lean)),
            "u_ring1": (
                radius * 0.74,
                *second,
            ),
            "u_ring2": (radius * 0.50, *third),
            "u_gain": (gain * pulse, gain * inner * 0.8, gain * inner * (0.7 + 0.8 * kick)),
            "u_height": height,
            "u_warmth": warmth,
            "u_flare": self.value("flare")
            * (0.12 + (0.55 + 0.75 * kick + 1.2 * burst) * warmth)
            * (1 - 0.6 * inner * free),
            "u_arc": (self.arc, 1.0 if s.drums else 0.35, self.value("mist"), self.value("swell") * still),
            "u_kicks0": tuple(ages[:4]),
            "u_kicks1": tuple(ages[4:]),
            "u_figure": (0.15, 1.6),
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio))
    halo = HaloModule(HaloParams(width=width, height=height, name="halo", score=score))
    out = halo.finish(exposure=0.2, vignette=0.4, grain=0.25)
    controls(halo, group="halo")
    controls(out, group="grade")

    def tick(t: float) -> BaseAVModule:
        score.update(t)
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
