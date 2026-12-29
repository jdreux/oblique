"""Thin lines on black through DisplaceModule, finished."""

from pathlib import Path

from oblique import BaseAVModule, BaseAVParams, ObliquePatch
from oblique.modules.effects.displace import DisplaceModule


class Lines(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("ref_finish.frag"))

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_resolution": self._resolve_resolution(), "u_time": t}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    out = Lines(BaseAVParams(width=width, height=height)).to(DisplaceModule, amount=0.05).finish()
    return ObliquePatch(tick_callback=lambda t: out)
