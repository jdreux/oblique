"""Rendering helpers for Oblique's Shadertoy‑style pipeline.

The renderer draws a fullscreen quad using a fixed vertex shader while fragment
shaders provide all visual logic.  It also offers utilities for off‑screen
passes and ping‑pong rendering used by :class:`~oblique.modules.core.base_av_module.BaseAVModule`.
The implementation targets OpenGL 3.3 / GLSL 330 and is primarily tested on
Apple Silicon.
"""

import os
from collections import OrderedDict
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

import moderngl
import numpy as np

from oblique.core.errors import NotFoundError, ObliqueError, add_warning, format_error
from oblique.core.frame import frame_serial, run_at_frame_end
from oblique.core.logger import error, warning
from oblique.core.paths import resolve_asset_path
from oblique.core.shader_preprocessor import compile_error, preprocess_shader

if TYPE_CHECKING:
    from oblique.modules.core.base_av_module import BaseAVModule, Uniforms


@dataclass
class ShaderCacheEntry:
    """Container for shader resources cached by this module."""

    program: moderngl.Program
    vao: moderngl.VertexArray
    vbo: moderngl.Buffer
    mtime: float
    source: str = ""  # with its includes expanded


@dataclass
class RenderStats:
    """Counts of the GL textures and framebuffers made, for ``oblique bench``.

    ``texture_bytes`` estimates the textures still alive: level 0 only, and only textures
    reported through :meth:`count_texture`.
    """

    textures_created: int = 0
    framebuffers_created: int = 0
    texture_bytes: int = 0

    def count_texture(self, texture: Any, size: tuple[int, int], components: int, dtype: str) -> None:
        nbytes = size[0] * size[1] * components * int(dtype[1:])
        texture.extra = nbytes  # read back on release, so a second release counts once
        self.textures_created += 1
        self.texture_bytes += nbytes

    def release_texture(self, texture: Any) -> None:
        nbytes = getattr(texture, "extra", None)
        if isinstance(nbytes, int):
            self.texture_bytes -= nbytes
            texture.extra = None

    def count_framebuffer(self) -> None:
        self.framebuffers_created += 1

    def reset(self) -> None:
        self.textures_created = self.framebuffers_created = self.texture_bytes = 0


stats = RenderStats()

_shader_cache: dict[str, ShaderCacheEntry] = {}
_last_good_cache: dict[str, ShaderCacheEntry] = {}
_texture_cache: OrderedDict[str, moderngl.Texture] = OrderedDict()
_TEXTURE_CACHE_MAX_SIZE = 64
_hot_reload_shaders_enabled = False
_debug_mode = False
_ctx: moderngl.Context | None = None


def set_hot_reload_shaders(enabled: bool) -> None:
    """Enable or disable automatic shader reloading.

    When enabled, shaders are reloaded from disk every time ``render_fullscreen_quad``
    or ``blend_textures`` is called, bypassing the internal shader cache.

    Args:
        enabled: If ``True``, always reload shaders from file.
    """
    global _hot_reload_shaders_enabled
    _hot_reload_shaders_enabled = enabled


def set_debug_mode(enabled: bool) -> None:
    """Enable or disable debug checks for shader/uniform contracts."""
    global _debug_mode
    _debug_mode = enabled


def _program_binding_names(program: Any) -> set[str]:
    """Collect iterable binding/member names exposed by a shader program."""
    names: set[str] = set()
    try:
        if hasattr(program, "keys"):
            names.update(str(name) for name in program.keys())
    except Exception:
        pass

    try:
        for member in program:
            names.add(str(getattr(member, "name", member)))
    except Exception:
        pass
    return names


def set_ctx(ctx: moderngl.Context) -> None:
    """
    Set the context globally.
    """
    global _ctx
    _ctx = ctx


def cleanup_shader_cache() -> None:
    """Release all cached shader resources.

    Call this when shutting down the application to avoid leaking GPU resources.
    """
    global _shader_cache
    for entry in _shader_cache.values():
        _release_shader_cache_entry(entry)
    _shader_cache.clear()


def drop_changed_shaders() -> None:
    """Release the cached shaders whose source, includes and all, differs from what was compiled.

    Call it between runs that share a context, after :func:`cleanup_last_good_cache`.
    """
    for path, entry in list(_shader_cache.items()):
        try:
            unchanged = preprocess_shader(path).source == entry.source
        except (OSError, ObliqueError):
            unchanged = False  # compiling it again reports what is wrong
        if not unchanged:
            _release_shader_cache_entry(_shader_cache.pop(path))


def cleanup_last_good_cache() -> None:
    """Release all cached last-known-good shader resources."""
    global _last_good_cache, _shader_cache
    active_entry_ids = {id(entry) for entry in _shader_cache.values()}
    for entry in _last_good_cache.values():
        if id(entry) not in active_entry_ids:
            _release_shader_cache_entry(entry)
    _last_good_cache.clear()


def cleanup_texture_cache() -> None:
    """Release all cached textures.

    Must be called when the OpenGL context is about to be destroyed so that
    subsequent contexts do not receive stale texture handles.
    """
    global _texture_cache
    for tex in _texture_cache.values():
        _release_texture(tex)
    _texture_cache.clear()


def _enforce_texture_cache_limit() -> None:
    """Evict least-recently-used textures when cache exceeds its size cap.

    A texture may be read until the frame that handed it out ends, so an open frame puts this off.
    """
    if len(_texture_cache) > _TEXTURE_CACHE_MAX_SIZE and frame_serial() is not None:
        run_at_frame_end(_enforce_texture_cache_limit)
        return
    while len(_texture_cache) > _TEXTURE_CACHE_MAX_SIZE:
        _, stale = _texture_cache.popitem(last=False)
        _release_texture(stale)


def release_texture_reference(texture: moderngl.Texture) -> None:
    """Remove a texture from cache and release its GPU resources, at the end of the frame if one is open."""
    keys = [key for key, cached in _texture_cache.items() if cached is texture]
    for key in keys:
        _texture_cache.pop(key, None)

    if frame_serial() is not None:
        run_at_frame_end(partial(_release_texture, texture))
    else:
        _release_texture(texture)


def _release_texture(texture: moderngl.Texture) -> None:
    stats.release_texture(texture)
    try:
        texture.release()
    except Exception:
        pass


def _release_shader_cache_entry(entry: ShaderCacheEntry) -> None:
    """Safely release program, VAO and VBO resources from a cache entry."""
    if entry is not None:
        try:
            entry.vao.release()
        except Exception:
            warning("Failed to release VAO")
        try:
            entry.vbo.release()
        except Exception:
            warning("Failed to release VBO")
        try:
            entry.program.release()
        except Exception:
            warning("Failed to release program")


def _shader_mtime(path: str, name: str) -> float:
    try:
        return os.path.getmtime(path)
    except FileNotFoundError as exc:
        raise NotFoundError("SHADER_NOT_FOUND", f"Shader file not found: {name}", details={"path": path}) from exc


def _compile(ctx: moderngl.Context, path: str, vertex_shader: str) -> tuple[moderngl.Program, str]:
    """Compile the fragment shader at *path* and return it with its expanded source.

    A failure names the file and line at fault.
    """
    shader = preprocess_shader(path)
    try:
        return ctx.program(vertex_shader=vertex_shader, fragment_shader=shader.source), shader.source
    except moderngl.Error as exc:
        raise compile_error(str(exc), shader) from exc


def _warn_uniforms(code: str, names: list[str], shader_path: str, module: str | None) -> None:
    """Report a mismatch between a module's uniforms and its shader."""
    what = (
        "Python provides but shader ignores" if code == "UNIFORM_EXTRA" else "Shader expects but Python doesn't provide"
    )
    diagnostic = ObliqueError(
        code,
        f"{module or 'a pass'}: {what}: {names}",
        "Make the uniform names returned by prepare_uniforms match the shader's.",
        shader_path,
        details={"module": module, "uniforms": names},
    )
    add_warning(diagnostic)
    warning(format_error(diagnostic, "warning"))


def render_fullscreen_quad(  # noqa: C901
    ctx: moderngl.Context, frag_shader_path: str, uniforms: dict[str, Any], module_name: str | None = None
) -> tuple[moderngl.Program, moderngl.VertexArray, moderngl.Buffer]:
    """Draw a fullscreen quad with a stock vertex shader.

    The fragment shader is compiled and paired with a minimal vertex shader that
    outputs a fullscreen triangle strip—mirroring Shadertoy where all creative
    logic lives in the fragment shader.  Compiled programs and buffers are
    cached for reuse.

    Returns
    -------
    tuple
        ``(program, vao, vbo)`` for optional manual management.
    """
    global _shader_cache, _last_good_cache, _hot_reload_shaders_enabled, _debug_mode

    resolved_path = str(resolve_asset_path(frag_shader_path))

    current_mtime = _shader_mtime(resolved_path, frag_shader_path)
    if resolved_path in _shader_cache:
        cached = _shader_cache[resolved_path]
        if _hot_reload_shaders_enabled and current_mtime > cached.mtime:
            # Keep resources alive when this is also our last-known-good fallback.
            if _last_good_cache.get(resolved_path) is not cached:
                _release_shader_cache_entry(cached)
            del _shader_cache[resolved_path]

    if resolved_path not in _shader_cache:
        vertex_shader = """
            #version 330
            in vec2 in_vert;
            in vec2 in_uv;
            out vec2 v_uv;
            void main() {
                v_uv = in_uv;
                gl_Position = vec4(in_vert, 0.0, 1.0);
            }
        """
        try:
            program, source = _compile(ctx, resolved_path, vertex_shader)
        except ObliqueError as failure:
            fallback = _last_good_cache.get(resolved_path)
            if fallback is None:
                raise
            warning(f"Shader compile failed for {frag_shader_path}; using last good shader: {format_error(failure)}")
            _shader_cache[resolved_path] = fallback
            program, vao, vbo = fallback.program, fallback.vao, fallback.vbo
        else:
            vertices = np.array(
                [
                    -1.0,
                    -1.0,
                    0.0,
                    0.0,
                    1.0,
                    -1.0,
                    1.0,
                    0.0,
                    -1.0,
                    1.0,
                    0.0,
                    1.0,
                    1.0,
                    1.0,
                    1.0,
                    1.0,
                ],
                dtype="f4",
            )
            vbo = ctx.buffer(vertices.tobytes())
            vao = ctx.simple_vertex_array(program, vbo, "in_vert", "in_uv")
            cache_entry = ShaderCacheEntry(program, vao, vbo, current_mtime, source)

            previous_last_good = _last_good_cache.get(resolved_path)
            if previous_last_good is not None and previous_last_good is not cache_entry:
                _release_shader_cache_entry(previous_last_good)

            _shader_cache[resolved_path] = cache_entry
            _last_good_cache[resolved_path] = cache_entry
    else:
        cached_entry = _shader_cache[resolved_path]
        program, vao, vbo = cached_entry.program, cached_entry.vao, cached_entry.vbo

    if _debug_mode:
        shader_uniforms = _program_binding_names(program)
        provided_uniforms = {str(name) for name in uniforms}
        extra = provided_uniforms - shader_uniforms
        missing = shader_uniforms - provided_uniforms - {"in_vert", "in_uv"}
        extra.discard("u_resolution")  # offered to every shader
        if extra:
            _warn_uniforms("UNIFORM_EXTRA", sorted(extra), resolved_path, module_name)
        if missing:
            _warn_uniforms("UNIFORM_MISSING", sorted(missing), resolved_path, module_name)

    # Set uniforms efficiently
    texture_unit = 0
    for name, value in uniforms.items():
        if name in program:
            if isinstance(value, moderngl.Texture):
                # Preserve texture-defined filtering unless explicitly configured at creation.
                value.use(location=texture_unit)
                program[name] = texture_unit
                texture_unit += 1
            else:
                # Direct uniform assignment
                program[name] = value

    vao.render(moderngl.TRIANGLE_STRIP)
    return program, vao, vbo


def render_to_texture(
    module: "BaseAVModule",
    width: int,
    height: int,
    frag_shader_path: str,
    uniforms: "Uniforms",
    filter: int = moderngl.NEAREST,
    cache_tag: str = "",
) -> moderngl.Texture:
    """Render a module pass to an off‑screen texture.

    Used by modules to build feedback chains, ping‑pong buffers and other
    intermediate passes. Each pass uses the same stock vertex shader as
    :func:`render_fullscreen_quad`.

    The optional ``cache_tag`` creates distinct cache entries for multiple
    off‑screen passes of identical resolution within a module.
    """
    global _texture_cache
    global _ctx

    if _ctx is None:
        raise RuntimeError("OpenGL Context not set")

    cache_key = f"{module.__class__.__name__}_{cache_tag}_{width}_{height}_{filter}"

    if cache_key in _texture_cache:
        tex = _texture_cache[cache_key]
        _texture_cache.move_to_end(cache_key)
    else:
        tex = _ctx.texture((width, height), 4, dtype="f4", alignment=1)
        stats.count_texture(tex, (width, height), 4, "f4")
        tex.filter = (filter, filter)
        tex.repeat_x = False
        tex.repeat_y = False

    fbo = _ctx.framebuffer(color_attachments=[tex])
    stats.count_framebuffer()
    try:
        _ctx.viewport = (0, 0, width, height)
        fbo.use()
        _ctx.clear(0.0, 0.0, 0.0, 1.0)

        # Render the shader to the texture
        render_fullscreen_quad(_ctx, frag_shader_path, dict(uniforms), type(module).__name__)
    except Exception as e:
        error(f"Error rendering to texture: {e}")
        raise e
    finally:
        fbo.release()

    _texture_cache[cache_key] = tex
    _texture_cache.move_to_end(cache_key)
    _enforce_texture_cache_limit()

    return tex


def blend_textures(
    width: int,
    height: int,
    tex0: moderngl.Texture,
    tex1: moderngl.Texture,
    blend_shader_path: str,
) -> moderngl.Texture:
    """
    Blend two textures using the specified blend shader and return the result as a new texture.
    """
    global _ctx

    if _ctx is None:
        raise RuntimeError("OpenGL Context not set")

    ctx = _ctx
    out_tex = ctx.texture((width, height), 4, dtype="f1", alignment=1)
    stats.count_texture(out_tex, (width, height), 4, "f1")
    out_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
    out_tex.repeat_x = False
    out_tex.repeat_y = False

    fbo = ctx.framebuffer(color_attachments=[out_tex])
    stats.count_framebuffer()
    try:
        ctx.viewport = (0, 0, width, height)
        fbo.use()
        ctx.clear(0.0, 0.0, 0.0, 1.0)

        global _shader_cache, _hot_reload_shaders_enabled

        current_mtime = _shader_mtime(blend_shader_path, blend_shader_path)
        if blend_shader_path in _shader_cache:
            cached = _shader_cache[blend_shader_path]
            if _hot_reload_shaders_enabled and current_mtime > cached.mtime:
                _release_shader_cache_entry(cached)
                del _shader_cache[blend_shader_path]

        if blend_shader_path not in _shader_cache:
            vertex_shader = """
                #version 330
                in vec2 in_vert;
                in vec2 in_uv;
                out vec2 v_uv;
                void main() {
                    v_uv = in_uv;
                    gl_Position = vec4(in_vert, 0.0, 1.0);
                }
            """
            program, source = _compile(ctx, blend_shader_path, vertex_shader)
            vertices = np.array(
                [
                    -1.0,
                    -1.0,
                    0.0,
                    0.0,
                    1.0,
                    -1.0,
                    1.0,
                    0.0,
                    -1.0,
                    1.0,
                    0.0,
                    1.0,
                    1.0,
                    1.0,
                    1.0,
                    1.0,
                ],
                dtype="f4",
            )
            vbo = ctx.buffer(vertices.tobytes())
            vao = ctx.simple_vertex_array(program, vbo, "in_vert", "in_uv")
            _shader_cache[blend_shader_path] = ShaderCacheEntry(program, vao, vbo, current_mtime, source)
        else:
            cached_entry = _shader_cache[blend_shader_path]
            program, vao, vbo = cached_entry.program, cached_entry.vao, cached_entry.vbo

        # Efficient texture binding
        tex0.use(location=0)
        tex1.use(location=1)

        if "u_tex0" in program:
            program["u_tex0"] = 0
        if "u_tex1" in program:
            program["u_tex1"] = 1
        if "u_resolution" in program:
            program["u_resolution"] = (width, height)

        vao.render(moderngl.TRIANGLE_STRIP)
    finally:
        fbo.release()

    return out_tex
