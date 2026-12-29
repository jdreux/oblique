"""Thin lines on black through BloomModule and GradeModule."""

from pathlib import Path

from oblique import BaseAVModule, BaseAVParams, ObliquePatch


class Lines(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_name("ref_finish.frag"))

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_resolution": self._resolve_resolution(), "u_time": t}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    finished = Lines(BaseAVParams(width=width, height=height)).finish()
    return ObliquePatch(tick_callback=lambda t: finished)
