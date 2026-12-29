# modules/file_texture_module.py

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Tuple

import moderngl
from PIL import Image

from oblique.core.errors import media_not_found
from oblique.core.paths import resolve_asset_path
from oblique.core.registry import oblique_module
from oblique.core.renderer import stats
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
    aspect_mode: AspectMode = field(
        default=AspectMode.PRESERVE,
        metadata={
            "description": "How the source image is fit into the output frame.",
            "enum_values": ["stretch", "preserve", "cover", "fill"],
        },
    )


class MediaUniforms(Uniforms, total=True):
    u_resolution: Tuple[int, int]
    u_img_resolution: Tuple[int, int]
    u_aspect_mode: int
    u_transform: Tuple[float, float, float, float]  # scale_x, scale_y, offset_x, offset_y
    u_tex: moderngl.Texture


@oblique_module(
    category="core",
    description="Loads image files into textures with configurable aspect handling.",
    tags=["static", "clean", "muted", "composite"],
    cost_hint="low",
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
        self.aspect_mode = params.aspect_mode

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

        self.image = Image.open(source_path).convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        self.img_width, self.img_height = self.image.size
        self.texture = None

    def _upload_texture(self, ctx: moderngl.Context):
        if self.texture is None:
            self.texture = ctx.texture(
                (self.img_width, self.img_height),
                4,
                self.image.tobytes(),
            )
            stats.count_texture(self.texture, (self.img_width, self.img_height), 4, "f1")
            self.texture.build_mipmaps()
            self.texture.repeat_x = False
            self.texture.repeat_y = False

    def _compute_transform(self, width: int, height: int):
        # Returns (scale_x, scale_y, offset_x, offset_y) for the shader
        iw, ih = self.img_width, self.img_height
        ow, oh = width, height
        img_aspect = iw / ih
        out_aspect = ow / oh

        mode = self.aspect_mode
        if mode == AspectMode.STRETCH:
            return (1.0, 1.0, 0.0, 0.0)
        elif mode == AspectMode.PRESERVE:
            # Letterbox: fit inside, black bars
            if img_aspect > out_aspect:
                scale = out_aspect / img_aspect
                return (1.0, scale, 0.0, (1.0 - scale) / 2)
            else:
                scale = img_aspect / out_aspect
                return (scale, 1.0, (1.0 - scale) / 2, 0.0)
        elif mode == AspectMode.COVER:
            # Fill and crop (like CSS background-cover)
            if img_aspect > out_aspect:
                scale = img_aspect / out_aspect
                return (scale, 1.0, (1.0 - scale) / 2, 0.0)
            else:
                scale = out_aspect / img_aspect
                return (1.0, scale, 0.0, (1.0 - scale) / 2)
        elif mode == AspectMode.FILL:
            # Fill one dimension, leave leftover (no centering/cropping)
            if img_aspect > out_aspect:
                scale = out_aspect / img_aspect
                return (1.0, scale, 0.0, 0.0)
            else:
                scale = img_aspect / out_aspect
                return (scale, 1.0, 0.0, 0.0)
        else:
            return (1.0, 1.0, 0.0, 0.0)

    def prepare_uniforms(self, t: float) -> MediaUniforms:
        width = self._resolve_param(self.params.width)
        height = self._resolve_param(self.params.height)
        transform = self._compute_transform(width, height)
        assert self.texture is not None, "Media module texture is not loaded. Did you call render_texture()?"

        uniforms: MediaUniforms = {
            "u_resolution": (self._resolve_param(self.params.width), self._resolve_param(self.params.height)),
            "u_img_resolution": (self.img_width, self.img_height),
            "u_aspect_mode": int(self.aspect_mode),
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
        self._upload_texture(ctx)
        return super().render_texture(ctx, width, height, t)
