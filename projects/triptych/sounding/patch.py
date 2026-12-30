"""Sounding: a hall in the dark that only sound can show.

    intro       each chord goes out like a sonar ping and brings back points of stone
    first drop  kicks light the vaults in contour lines, and every fourth one is red
    breakdown   the hall opens into a great room, where a red body hangs and turns
    second drop the hall twists, and the body flies ahead
    outro       the last echoes, then nothing

Run it with ``oblique live projects.triptych.sounding.patch --width 1920 --height 1080``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from oblique import AudioFeatures, ObliquePatch
from oblique.core.live_api import controls
from oblique.core.params import param
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, ParamFloat, ParamInt, Uniforms
from oblique.processing.motion import Ease
from oblique.processing.score import NEVER, Score
from projects.triptych.track import audio_input

ROOM = 21.0  # radius of the great room, in metres
AXIS = 2.6  # height of the line the hall twists about


@dataclass
class SoundingParams(BaseAVParams):
    """What a performer can lean on. Everything else follows the music."""

    score: Score = field(kw_only=True)
    light: ParamFloat = param(1.0, min=0.0, max=3.0, doc="Light of the waves.")
    pace: ParamFloat = param(1.0, min=0.0, max=4.0, doc="Speed of the walk.")
    sound: ParamFloat = param(21.0, min=5.0, max=60.0, unit="m/s", doc="Speed of the waves.")
    tear: ParamFloat = param(1.0, min=0.0, max=4.0, doc="How far high drums tear the picture.")
    red: ParamFloat = param(1.0, min=0.0, max=2.0, doc="Strength of the red waves.")

    samples: ParamInt = param(1, min=1, max=8, doc="Looks per pixel. More is smoother and slower; use 3 for a video.")


class SoundingUniforms(Uniforms, total=True):
    u_samples: int
    u_camera: tuple[float, float, float, float]
    u_look: tuple[float, float, float, float]
    u_hall: tuple[float, float, float, float]
    u_dome: tuple[float, float]
    u_body: tuple[float, float, float, float]
    u_kicks0: tuple[float, float, float, float]
    u_kicks1: tuple[float, float, float, float]
    u_chords: tuple[float, float, float, float]
    u_ink: tuple[float, float, float, float]
    u_red: tuple[float, float]
    u_tear: tuple[float, float, float, float]


class SoundingModule(BaseAVModule[SoundingParams, SoundingUniforms]):
    """A vaulted hall lit by wave fronts of sound, staged by a :class:`Score`."""

    metadata = {"name": "SoundingModule", "description": "A hall that sound lights.", "parameters": {}}
    frag_shader_path = str(Path(__file__).parent / "hall.frag")

    def __init__(self, params: SoundingParams) -> None:
        super().__init__(params)
        self.z = 0.0
        self.pace = Ease(0.7, 0.8)
        self.side, self.up = Ease(0.0, 2.2), Ease(0.06, 2.2)
        self.high = Ease(1.5, 2.5)
        self.lines = Ease(0.0, 1.5)
        self.twist, self.zoom = Ease(0.0, 5.0), Ease(1.35, 2.0)
        self.room = 0.0  # z of the middle of the great room
        self.turn = 0.0
        self.was = (False, 0)

    def prepare_uniforms(self, t: float) -> SoundingUniforms:
        s = self.params.score
        f, dt = s.f, s.dt
        kick = f.kick if s.drums else 0.0
        rest = s.drop == 1 and not s.drums
        late = s.drums and s.since > 10.0
        flight = s.drop >= 2

        now = (s.drums, s.drop)
        if now != self.was and rest:
            self.room = self.z + ROOM + 5.0
        self.was = now

        # The walk: slow, then steady, slowing down in the great room, then a flight
        pace = 5.2 if flight and s.drums else 0.8 if flight else 1.7 if s.drums else 2.4 if rest else 0.9
        if rest:
            pace *= max(0.08, min(1.0, (self.room - 15.0 - self.z) / 8.0))
        self.z += dt * self.pace.to(pace, dt) * self.value("pace")

        side = 0.62 if late and not flight else 0.0
        up = 0.22 if late and not flight else 0.16 if rest else 0.02 if flight else 0.10
        side = self.side.to(side, dt) + 0.05 * math.sin(0.23 * t)
        up = self.up.to(up, dt) + 0.02 * math.sin(0.31 * t + 1.0)
        high = self.high.to(AXIS if flight else 1.9 if rest else 1.5, dt, 0.4 if flight else None)
        zoom = self.zoom.to(1.15 if flight else 1.0 if rest else 1.35, dt)
        twist = self.twist.to((0.10 if late else 0.055) if flight else 0.0, dt)
        lines = self.lines.to(1.0 if s.drums else 0.0, dt)

        self.turn += dt * ((0.9 if flight else 0.35) + 2.2 * kick)
        if rest:
            dome, body = (self.room, ROOM), (6.6, self.room, 3.9 + 0.5 * s.chord, self.turn)
        elif flight:
            body = (AXIS, self.z + 9.0 + 1.5 * math.sin(0.7 * t) - 1.2 * kick, 0.95 + 0.35 * kick, self.turn)
            dome = (0.0, 0.0)
        else:
            dome, body = (0.0, 0.0), (0.0, 0.0, 0.0, 0.0)

        roll = 0.03 * math.sin(0.19 * t) + 0.25 * twist * math.sin(0.4 * t)
        light = self.value("light")
        glow = math.exp(-0.6 * s.since) if flight and not s.drums else 1.0  # the body is the last to go
        beat = s.kicks if s.drop else [NEVER] * 8
        # Hats come and go too fast to follow, so the tearing keeps one shape for a twelfth of a second
        tear = max(f.hat - 0.25, 0.0) * self.value("tear") * (1.0 if flight else 0.35) if s.drums else 0.0
        return {
            "u_resolution": self._resolve_resolution(),
            "u_samples": max(round(self.value("samples")), 1),
            "u_camera": (
                0.35 * math.sin(0.17 * t),
                high,
                self.z,
                roll,
            ),
            "u_look": (side, up, zoom + 0.03 * kick, twist),
            "u_hall": (2.35, 3.1, 3.2, 15.0),
            "u_dome": dome,
            "u_body": body,
            "u_kicks0": tuple(beat[:4]),
            "u_kicks1": tuple(beat[4:]),
            "u_chords": tuple(s.chords),
            "u_ink": (light, light * (0.35 if s.drums else 1.5), lines, glow),
            "u_red": (f.kick_count % 4, self.value("red") if s.drop else 0.0),
            "u_tear": (tear, float(int(t * 12.0) % 97), 0.16 if s.drums else 0.10, self.value("sound")),
        }


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the patch."""
    audio = audio_input()
    score = Score(AudioFeatures(audio))
    hall = SoundingModule(SoundingParams(width=width, height=height, name="hall", score=score))
    out = hall.finish(exposure=0.5, vignette=0.35, grain=0.3)
    controls(hall, group="hall")
    controls(out, group="grade")

    def tick(t: float) -> BaseAVModule:
        score.update(t)
        return out

    return ObliquePatch(audio_output=audio, tick_callback=tick)
