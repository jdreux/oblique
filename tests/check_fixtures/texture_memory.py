"""Seventeen full-size 32-bit passes: little at a preview size, over 512 MB at 1080p."""

from oblique import ObliquePatch, TexturePass
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams
from tests.check_fixtures.common import HERE

SHADER = str(HERE / "texture_memory.frag")
PASS_SHADER = str(HERE / "texture_memory_pass.frag")


class Wasteful(BaseAVModule):
    frag_shader_path = SHADER
    texture_format = "rgba32f"

    def __init__(self, params: BaseAVParams) -> None:
        super().__init__(params)
        self.passes = [TexturePass(PASS_SHADER, name=f"copy-{i}", inherit_parent_uniforms=False) for i in range(16)]

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_time": t, **{f"u_copy{i}": each for i, each in enumerate(self.passes)}}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    module = Wasteful(BaseAVParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: module)
