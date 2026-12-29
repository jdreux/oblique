"""Thin lines that stand still, carried by FlowFieldModule, finished.

A moving source is drawn once a frame, so its trails depend a little on the frame rate.
"""

from pathlib import Path

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.modules.effects.flow_field import FlowFieldModule


class Lines(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("ref_finish.frag"))

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_resolution": self._resolve_resolution(), "u_time": 0.7}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    out = Lines(BaseAVParams(width=width, height=height)).to(FlowFieldModule).finish()
    return ObliquePatch(tick_callback=lambda t: out)
