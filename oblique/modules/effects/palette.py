"""Colour a picture by its brightness."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Union

from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamTexture,
    Uniforms,
)

_Colour = tuple[float, float, float]
ParamPalette = Union[str, list, Callable[[], Any]]

_MAX_COLOURS = 5


def _from_srgb(hex_colour: str) -> _Colour:
    channels = (int(hex_colour[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)


# Linear light, from the shadows to the highlights. The first three are the palettes of umbra.frag.
PALETTES: dict[str, tuple[_Colour, ...]] = {
    "ember": ((0.17, 0.008, 0.035), (1.0, 0.105, 0.006), (1.0, 0.62, 0.34)),
    "ultraviolet": ((0.02, 0.07, 0.20), (0.13, 0.20, 1.0), (0.86, 0.95, 1.0)),
    "bone": ((0.30, 0.006, 0.012), (0.42, 0.42, 0.44), (1.0, 0.97, 0.92)),
    "ice": (_from_srgb("#0b2c55"), _from_srgb("#2f9fd0"), _from_srgb("#e6f7ff")),
    "mono": ((1.0, 1.0, 1.0), (1.0, 1.0, 1.0)),
}


@dataclass
class PaletteParams(BaseAVParams):
    """Parameters of the colouring."""

    input_texture: ParamTexture = field(metadata={"description": "Linear light."})
    palette: ParamPalette = field(
        default="ember",
        metadata={
            "enum_values": list(PALETTES),
            "description": "A name, or a list of 2 to 5 colours from shadows to highlights, "
            'each "#rrggbb" or (r, g, b) from 0 to 1, as seen on screen.',
        },
    )
    shift: ParamFloat = param(
        0.0,
        min=-2.0,
        max=2.0,
        doc="Moves along the palette, turning back at its ends; 2 is a full round trip.",
    )
    contrast: ParamFloat = param(
        1.0,
        min=0.0,
        max=4.0,
        doc="How far apart in the palette dark and bright are. Brightness itself does not change.",
    )
    mix: ParamFloat = param(1.0, min=0.0, max=1.0, doc="0 is the input, 1 the coloured picture.")


class PaletteUniforms(Uniforms, total=True):
    u_input_texture: BaseAVModule
    u_stops: list[_Colour]
    u_stop_count: int
    u_shift: float
    u_contrast: float
    u_mix: float


@oblique_module(
    category="effects",
    description="Colours the input by its brightness through a palette (ember, ultraviolet, bone, ice, mono "
    "or your colours), keeping how bright each pixel is.",
    tags=["color-grade", "palette", "clean"],
    cost_hint="low",
    output="linear",
    example='source.to(PaletteModule, palette="ice").finish()  # or palette=["#140022", "#ff3d00", "#fff1dd"]',
)
class PaletteModule(BaseAVModule[PaletteParams, PaletteUniforms]):
    """Gives each pixel the hue the palette has at its brightness. Black stays black.

    A hue too strong for the brightness, such as pure red on a white line, fades towards white.
    """

    metadata = {
        "name": "PaletteModule",
        "description": "Colour by brightness.",
        "parameters": PaletteParams.__annotations__,
    }
    frag_shader_path = "modules/effects/shaders/palette.frag"
    expects_linear = True

    def __init__(self, params: PaletteParams) -> None:
        if not callable(params.palette):
            palette_stops(params.palette)  # fail when the patch is built, not at the first frame
        super().__init__(params)
        self.texture_pass.name = "palette"

    def prepare_uniforms(self, t: float) -> PaletteUniforms:
        stops = palette_stops(self._resolve_param(self.params.palette))
        return {
            "u_resolution": self._resolve_resolution(),
            "u_input_texture": self.params.input_texture,
            "u_stops": stops + [stops[-1]] * (_MAX_COLOURS - len(stops)),
            "u_stop_count": len(stops),
            "u_shift": self.value("shift"),
            "u_contrast": max(self.value("contrast"), 0.0),
            "u_mix": min(max(self.value("mix"), 0.0), 1.0),
        }


def palette_stops(palette: str | list) -> list[_Colour]:
    """The colours of *palette* in linear light, each scaled to a brightness of 1, so only its hue counts."""
    if isinstance(palette, str):
        if palette not in PALETTES:
            raise ValueError(f"Unknown palette '{palette}'. Use one of: {', '.join(PALETTES)}, or a list of colours.")
        colours = list(PALETTES[palette])
    else:
        if not isinstance(palette, (list, tuple)) or not 2 <= len(palette) <= _MAX_COLOURS:
            raise ValueError(f"A palette is a name or a list of 2 to {_MAX_COLOURS} colours, got {palette!r}.")
        colours = [_colour(value) for value in palette]

    stops: list[_Colour | None] = []
    for r, g, b in colours:
        light = 0.2126 * r + 0.7152 * g + 0.0722 * b
        stops.append((r / light, g / light, b / light) if light > 0.0 else None)
    # Black has no hue of its own: it takes that of the nearest colour that has one.
    lit = [i for i, stop in enumerate(stops) if stop is not None]
    if not lit:
        return [(1.0, 1.0, 1.0)] * len(stops)
    return [stops[min(lit, key=lambda j: abs(i - j))] for i in range(len(stops))]


def _colour(value: Any) -> _Colour:
    if isinstance(value, str):
        if len(value) == 7 and value[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in value[1:]):
            return _from_srgb(value)
    elif isinstance(value, (list, tuple)) and len(value) == 3:
        if all(isinstance(c, (int, float)) and 0.0 <= c <= 1.0 for c in value):
            return _from_srgb("#%02x%02x%02x" % tuple(round(c * 255) for c in value))
    raise ValueError(f'A colour is "#rrggbb" or (r, g, b) with each from 0 to 1, got {value!r}.')
