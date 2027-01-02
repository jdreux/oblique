# modules/file_texture_module.py

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal, Tuple

import moderngl
from PIL import Image

from oblique.core.errors import media_not_found
from oblique.core.paths import resolve_asset_path
from oblique.core.registry import oblique_module
from oblique.core.renderer import target_pool
from oblique.modules.core.base_av_module import BaseAVModule, BaseAVParams, Uniforms


class AspectMode(int, Enum):
    STRETCH = 0
    PRESERVE = 1
    COVER = 2
    FILL = 3


@dataclass(kw_only=True)
class MediaParams(BaseAVParams):
    file_path: str = field(
        metadata={
            "description": "Path to the image file to load as a texture.",
        }
    )
    aspect_mode: AspectMode | Literal["stretch", "preserve", "cover", "fill"] = field(
        default=AspectMode.PRESERVE,
        metadata={
            "description": "How the source image is fit into the output frame.",
            "enum_values": ["stretch", "preserve", "cover", "fill"],
        },
    )


class MediaUniforms(Uniforms, total=True):
    u_resolution: Tuple[int, int]
    u_aspect_mode: int
    u_transform: Tuple[float, float, float, float]  # scale_x, scale_y, offset_x, offset_y
    u_tex: moderngl.Texture


@oblique_module(
    category="core",
    description="An image file as linear light, fitted to the frame. End the chain with finish().",
    tags=["image", "static", "clean", "composite"],
    cost_hint="low",
    output="linear",
    example='MediaModule(MediaParams(width=width, height=height, file_path="logo.png")).finish()',
)
class MediaModule(BaseAVModule[MediaParams, MediaUniforms]):
    """
    Loads an image file and outputs it as a texture, with aspect ratio handling.
    """

    metadata = {
        "name": "FileTextureModule",
        "description": "Outputs a texture from an image file with aspect ratio handling.",
        "parameters": MediaParams.__annotations__,
    }
    frag_shader_path: str = "modules/core/shaders/media-module.frag"

    def __init__(self, params: MediaParams):
        super().__init__(params)

        source_path = Path(self.params.file_path)
        candidate_paths = [source_path]
        if not source_path.is_absolute():
            asset_candidate = resolve_asset_path(self.params.file_path)
            if asset_candidate not in candidate_paths:
                candidate_paths.append(asset_candidate)

        for candidate in candidate_paths:
            if candidate.exists():
                source_path = candidate
                break
        else:
            searched = [candidate.resolve() for candidate in candidate_paths]
            raise media_not_found("Media", self.params.file_path, searched)

        self.params.file_path = str(source_path)
        mode = self.params.aspect_mode
        if isinstance(mode, str):  # the names that `describe` lists
            if mode.upper() not in AspectMode.__members__:
                raise ValueError(f"Unknown aspect_mode '{mode}'. Use one of: stretch, preserve, cover, fill.")
            self.params.aspect_mode = AspectMode[mode.upper()]

        self.image = Image.open(source_path).convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        self.img_width, self.img_height = self.image.size
        self.texture = None

    def _upload_texture(self) -> None:
        if self.texture is None:
            self.texture = target_pool().upload(self.uid, self.img_width, self.img_height, self.image.tobytes())
            self.texture.build_mipmaps()
            self.texture.repeat_x = False
            self.texture.repeat_y = False

    def _compute_transform(self, width: int, height: int):
        # Returns (scale_x, scale_y, offset_x, offset_y) for the shader
        iw, ih = self.img_width, self.img_height
        ow, oh = width, height
        img_aspect = iw / ih
        out_aspect = ow / oh

        mode = self.params.aspect_mode
        if mode == AspectMode.STRETCH:
            return (1.0, 1.0, 0.0, 0.0)
        # The transform takes frame UVs to image UVs: above 1 leaves bars, below 1 crops.
        wider = img_aspect > out_aspect
        if mode == AspectMode.COVER:
            scale_x, scale_y = (out_aspect / img_aspect, 1.0) if wider else (1.0, img_aspect / out_aspect)
        else:  # PRESERVE and FILL show the whole image
            scale_x, scale_y = (1.0, img_aspect / out_aspect) if wider else (out_aspect / img_aspect, 1.0)
        if mode == AspectMode.FILL:  # from the bottom left corner
            return (scale_x, scale_y, 0.0, 0.0)
        return (scale_x, scale_y, (1.0 - scale_x) / 2, (1.0 - scale_y) / 2)

    def prepare_uniforms(self, t: float) -> MediaUniforms:
        resolution = self._resolve_resolution()
        transform = self._compute_transform(*resolution)
        assert self.texture is not None, "Media module texture is not loaded. Did you call render_texture()?"

        uniforms: MediaUniforms = {
            "u_resolution": resolution,
            "u_aspect_mode": int(self.params.aspect_mode),
            "u_transform": transform,
            "u_tex": self.texture,
        }
        return uniforms

    def render_texture(
        self,
        ctx: moderngl.Context,
        width: int,
        height: int,
        t: float,
        filter=moderngl.NEAREST,
    ) -> moderngl.Texture:
        self._upload_texture()
        return super().render_texture(ctx, width, height, t)
