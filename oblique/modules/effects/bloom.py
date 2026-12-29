"""Glow around bright light, in linear space."""

from __future__ import annotations

from dataclasses import dataclass, field

import moderngl

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    ParamTexture,
    TexturePass,
    Uniforms,
)

_DOWN_SHADER = "modules/effects/shaders/bloom-down.frag"
_UP_SHADER = "modules/effects/shaders/bloom-up.frag"
_MAX_LEVELS = 6
# Height of the first level of the pyramid, whatever the size of the frame, so the glow is as wide at any size
_BASE_HEIGHT = 270


def bloom_passes(levels: int) -> list[TexturePass]:
    """A pyramid of passes, each half the size of the one before. The caller sets their sizes.

    Level 0 reads ``u_source``, which it inherits from the module's uniforms.
    """
    passes: list[TexturePass] = []
    for i in range(levels):
        uniforms: dict = {"u_level": i, "u_threshold": 0.0}
        if passes:
            uniforms["u_source"] = passes[-1]
        passes.append(
            TexturePass(frag_shader_path=_DOWN_SHADER, name=f"bloom{i}", filter=moderngl.LINEAR, uniforms=uniforms)
        )
    return passes


def size_passes(passes: list[TexturePass], width: int, height: int) -> None:
    """Give level 0 the size *width* by *height* and halve it for each level after."""
    for i, level in enumerate(passes):
        level.width = max(1, width >> i)
        level.height = max(1, height >> i)


def _sum_passes(down: list[TexturePass]) -> list[TexturePass]:
    """Passes that add the pyramid *down* up from its smallest level. The first one holds the whole glow."""
    up: list[TexturePass] = []
    below = down[-1]
    for i in range(max(len(down) - 2, 0), -1, -1):
        uniforms: dict = {"u_level_tex": down[i], "u_below": below}
        below = TexturePass(frag_shader_path=_UP_SHADER, name=f"glow{i}", filter=moderngl.LINEAR, uniforms=uniforms)
        up.insert(0, below)
    return up


@dataclass
class BloomParams(BaseAVParams):
    """Parameters of the glow."""

    input_texture: ParamTexture = field(metadata={"description": "Linear light."})
    threshold: ParamFloat = param(0.5, min=0.0, max=8.0, doc="Light below this does not glow. The edge is soft.")
    intensity: ParamFloat = param(0.6, min=0.0, max=4.0, doc="Strength of the glow.")
    radius: ParamFloat = param(0.5, min=0.0, max=1.0, doc="Share of the glow that reaches far, from tight to wide.")
    levels: ParamInt = param(5, min=1, max=_MAX_LEVELS, doc="Sizes of glow. Each one more doubles the reach.")


class BloomUniforms(Uniforms, total=True):
    u_source: BaseAVModule
    u_intensity: float
    u_glow: TexturePass


@oblique_module(
    category="effects",
    description="Soft glow around bright parts, in linear light. Follow it with GradeModule, or use finish().",
    tags=["bloom", "glow", "clean"],
    cost_hint="high",
    output="linear",
    example="source.to(BloomModule, threshold=1.0, intensity=0.8).to(GradeModule)  # or source.finish()",
)
class BloomModule(BaseAVModule[BloomParams, BloomUniforms]):
    """Adds a wide, soft glow of the light above ``threshold`` to the input. Black stays black."""

    metadata = {
        "name": "BloomModule",
        "description": "Glow in linear light.",
        "parameters": BloomParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/bloom-module.frag"
    expects_linear = True

    def __init__(self, params: BloomParams) -> None:
        super().__init__(params)
        self.texture_pass.name = "bloom"
        self._down: list[TexturePass] = []
        self._up: list[TexturePass] = []

    def render_texture(self, ctx, width, height, t, filter=moderngl.LINEAR):
        # The pyramid samples between pixels, so the source must be filtered linearly.
        return super().render_texture(ctx, width, height, t, moderngl.LINEAR)

    def prepare_uniforms(self, t: float) -> BloomUniforms:
        width, height = self._resolve_resolution()
        levels = min(max(round(self.value("levels")), 1), _MAX_LEVELS)
        if levels != len(self._down):
            self._down = bloom_passes(levels)
            self._up = _sum_passes(self._down)
        size_passes(self._down, max(1, round(_BASE_HEIGHT * width / max(1, height))), _BASE_HEIGHT)
        self._down[0].uniforms["u_threshold"] = max(self.value("threshold"), 0.0)

        # Each level counts `spread` times the one before. The weights add up to 1, so a glow
        # never holds more light than what it came from.
        spread = 0.35 * 4.0 ** min(max(self.value("radius"), 0.0), 1.0)
        weights = [spread**i for i in range(levels)]
        weights = [w / sum(weights) for w in weights]
        for i, glow in enumerate(self._up):
            glow.width, glow.height = self._down[i].width, self._down[i].height
            glow.uniforms["u_level_weight"] = weights[i]
            # The smallest level comes in unweighted, the sums above it already hold their weights
            bottom = i == len(self._up) - 1
            glow.uniforms["u_below_weight"] = (weights[-1] if levels > 1 else 0.0) if bottom else 1.0
        return {
            "u_resolution": (width, height),
            "u_source": self.params.input_texture,
            "u_intensity": self.value("intensity"),
            "u_glow": self._up[0],
        }
