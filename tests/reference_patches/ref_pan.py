"""Stripes panning sideways at a constant speed, so that judder shows. Not in ``reference_names()``."""

from pathlib import Path

from oblique import BaseAVModule, BaseAVParams, ObliquePatch

SCREENS_PER_SECOND = 0.25


class Pan(BaseAVModule):
    frag_shader_path = str(Path(__file__).with_suffix(".frag"))

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_offset": t * SCREENS_PER_SECOND % 1.0}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    pan = Pan(BaseAVParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: pan)
