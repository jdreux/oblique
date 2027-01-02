"""Morphogen: a pattern that grows on a sphere by one chemical rule, and changes when the rule does.

    intro       one cell divides, and its daughters divide
    first drop  the colony covers the body; every kick sends a wave of light over it
    breakdown   seen from close by, the cells join into folds
    second drop every kick tears a hole in the skin, and it grows in again;
                then it closes over, down to its pores
    outro       the pattern starves and the skin goes smooth

The rule is the Gray-Scott reaction, two numbers called feed and kill. Nothing else decides the pattern.

Run it with ``oblique live projects.triptych.morphogen.patch --width 1920 --height 1080``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import moderngl

from oblique import AudioFeatures, ObliquePatch
from oblique.core import profiler
from oblique.core.live_api import controls
from oblique.core.params import param
from oblique.core.renderer import render_to_texture, target_pool
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.motion import Ease
from oblique.processing.score import Score
from projects.triptych.track import audio_input

HERE = Path(__file__).parent
SIZE = 512  # of the map of the skin. The pattern has a fixed size in its pixels, so this sets how fine it is
STEP = 1 / 60  # seconds that `growth` steps of the reaction take
SEED = (0.47, 0.53, 0.0098)

# feed, kill: the regimes the piece passes through
DIVIDING = (0.0367, 0.0649)
FOLDS = (0.0370, 0.0600)
HEALING = (0.0290, 0.0570)
PORES = (0.0390, 0.0580)
STARVING = (0.0200, 0.0700)


@dataclass
class MorphogenParams(BaseAVParams):
    """What a performer can lean on. Everything else follows the music."""

    score: Score = field(kw_only=True)
    growth: ParamFloat = param(14.0, min=0.0, max=40.0, doc="Steps of the reaction in a sixtieth of a second.")
    relief: ParamFloat = param(0.085, min=0.0, max=0.25, doc="How far the pattern stands out of the skin.")
    waves: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Light of the waves that the kicks send out.")
    key: ParamFloat = param(1.0, min=0.0, max=3.0, doc="The light from the side.")

    samples: ParamInt = param(1, min=1, max=8, doc="Looks per pixel. More is smoother and slower; use 3 for a video.")


class MorphogenUniforms(Uniforms, total=True):
    u_skin: moderngl.Texture
    u_samples: int
    u_time: float
    u_view: tuple[float, float, float, float]
    u_turn: tuple[float, float, float, float]
    u_key: tuple[float, float, float]
    u_waves: tuple[float, float, float, float]
    u_from: tuple[float, float, float, float]
    u_glow: tuple[float, float, float, float]


class MorphogenModule(BaseAVModule[MorphogenParams, MorphogenUniforms]):
    """Gray-Scott reaction on a sphere, staged by a :class:`Score`."""

    metadata = {"name": "MorphogenModule", "description": "A reaction growing on a sphere.", "parameters": {}}
    frag_shader_path = str(HERE / "body.frag")

    def __init__(self, params: MorphogenParams) -> None:
        super().__init__(params)
        self._latest = 0
        self._fresh = True
        self._owed = 0.0
        self._kicks = 0  # heard so far
        self._skin: moderngl.Texture | None = None
        self.feed, self.kill = Ease(DIVIDING[0], 1.2), Ease(DIVIDING[1], 1.2)
        self.size, self.x, self.y = Ease(0.62, 3.0), Ease(0.0, 3.0), Ease(0.0, 3.0)
        self.key, self.inside = Ease(0.0, 2.5), Ease(0.0, 1.0)
        self.yaw = 0.0

    def release_history(self) -> None:
        super().release_history()
        self._fresh, self._skin = True, None

    def _render(self, ctx, width: int, height: int, t: float, filter: int) -> moderngl.Texture:
        self._skin = self._grow(ctx)
        return super()._render(ctx, width, height, t, filter)

    def _grow(self, ctx) -> moderngl.Texture:
        s = self.params.score
        rate = self.value("growth") * (1.0 if s.drop == 0 else 1.25 if s.drop == 1 else 1.6)
        self._owed = min(self._owed + rate * s.dt / STEP, 90.0)
        steps = int(self._owed)
        self._owed -= steps
        reset = self._fresh
        steps, self._fresh = max(steps, 1 if reset else 0), False
        uniforms = {
            "u_resolution": (SIZE, SIZE),
            "u_feed": self.feed.value,
            "u_kill": self.kill.value,
            "u_seed": SEED,
            "u_wound": (0.0, 0.0, 0.0, 0.0),
        }
        n = s.f.kick_count
        struck, self._kicks = n > self._kicks, n
        if struck and s.drums and s.drop >= 2:
            place = 0.12 + 0.15 * ((n * 0.618) % 1.0)  # out from the middle of the map
            uniforms["u_wound"] = (
                0.5 + place * math.cos(2.4 * n),
                0.5 + place * math.sin(2.4 * n),
                0.075 + 0.045 * ((n * 0.382) % 1.0),
                1.0,
            )
        for step in range(steps):
            uniforms["u_state"] = self._buffer(self._latest)
            uniforms["u_reset"] = float(reset and step == 0)
            if step == 1:
                uniforms["u_wound"] = (0.0, 0.0, 0.0, 0.0)
            self._latest = 1 - self._latest
            with profiler.gpu(type(self).__name__, self.uid, "grow", SIZE, SIZE):
                render_to_texture(
                    self,
                    SIZE,
                    SIZE,
                    str(HERE / "grow.frag"),
                    uniforms,
                    moderngl.LINEAR,
                    slot=f"skin:{self._latest}",
                    fmt="rgba32f",
                )
        return self._buffer(self._latest)

    def _buffer(self, index: int) -> moderngl.Texture:
        pool = target_pool()
        return pool.acquire_persistent(self.uid, f"skin:{index}", SIZE, SIZE, "rgba32f", moderngl.LINEAR).texture

    def prepare_uniforms(self, t: float) -> MorphogenUniforms:
        s = self.params.score
        f, dt = s.f, s.dt
        kick = f.kick if s.drums else 0.0
        over = s.drop >= 2 and not s.drums and s.since > 0.5
        rest = s.drop == 1 and not s.drums

        turn = s.drums and s.since > 10.0
        if s.drop >= 2:
            feed, kill = STARVING if over else PORES if turn else HEALING
        else:
            feed, kill = FOLDS if rest else DIVIDING
        self.feed.to(feed, dt)
        self.kill.to(kill, dt)

        # Wide, then close enough to lose the outline, then wide again and beating
        if s.drop == 0:
            size, x, y = 0.62, 0.0, 0.0
        elif rest:
            size, x, y = 2.1, 0.75, -1.05
        elif s.drop == 1:
            size, x, y = (1.15, -0.55, -0.25) if turn else (0.74, 0.0, 0.0)
        else:
            size, x, y = (0.70, 0.0, 0.0) if turn or over else (1.25, 0.65, -0.35)
        size, x, y = self.size.to(size, dt), self.x.to(x, dt), self.y.to(y, dt)
        beat = 1.0 + 0.030 * kick * (2.0 if s.drop >= 2 else 1.0)

        self.yaw += dt * (0.05 + 0.05 * f.energy)
        key = self.key.to(0.0 if over else 0.62 if rest else 0.85, dt) * self.value("key")
        swing = 0.35 * math.sin(0.09 * t)
        inside = self.inside.to(0.09 if rest else 0.03, dt) * (0.6 + 1.2 * s.chord)
        # Waves start at a new place every four kicks
        place = 2.4 * (f.kick_count // 4)
        start = (0.55 * math.cos(place), 0.55 * math.sin(place), 0.83)
        relief = self.value("relief") * (1.0 + 0.35 * kick)
        waves = [a if a < 5 else 99.0 for a in s.kicks[:4]]
        return {
            "u_resolution": self._resolve_resolution(),
            "u_skin": self._skin,
            "u_samples": max(round(self.value("samples")), 1),
            "u_time": t,
            "u_view": (x, y, size * beat, 0.03 * t),
            "u_turn": (
                0.55 * math.sin(self.yaw * 2.0),
                0.30 * math.sin(self.yaw * 1.3 + 0.5),
                relief,
                2.6 * key,
            ),
            "u_key": (-0.80 + swing, 0.60, 0.22),
            "u_waves": tuple(waves),
            "u_from": (*start, 1.5 * self.value("waves")),
            "u_glow": (0.22, inside, 0.7 + 0.5 * s.chord, 0.0),
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio))
    body = MorphogenModule(MorphogenParams(width=width, height=height, name="body", score=score))
    out = body.finish(exposure=0.1, vignette=0.4, grain=0.25)
    controls(body, group="body")
    controls(out, group="grade")

    def tick(t: float) -> BaseAVModule:
        score.update(t)
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
