"""What the fixtures share: a picture that moves, so that each one is wrong in a single way."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from oblique import BaseAVModule, BaseAVParams, ObliquePatch

HERE = Path(__file__).parent


class Shade(BaseAVModule):
    """Draws ``shader`` with ``u_time`` and whatever *uniforms* returns."""

    frag_shader_path = str(HERE / "moving.frag")

    def __init__(self, params: BaseAVParams, shader: str, uniforms: Callable[[float], dict] | None) -> None:
        self.frag_shader_path = str(HERE / shader)
        super().__init__(params)
        self.uniforms = uniforms

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_time": t, **(self.uniforms(t) if self.uniforms else {})}


def patch(
    width: int, height: int, shader: str = "moving.frag", uniforms: Callable[[float], dict] | None = None, audio=None
) -> ObliquePatch:
    module = Shade(BaseAVParams(width=width, height=height), shader, uniforms)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: module)
