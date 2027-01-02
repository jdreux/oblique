"""Rendering helpers for Oblique's Shadertoy‑style pipeline.

The renderer draws a fullscreen quad using a fixed vertex shader while fragment
shaders provide all visual logic.  It also offers utilities for off‑screen
passes and ping‑pong rendering used by :class:`~oblique.modules.core.base_av_module.BaseAVModule`.
The implementation targets OpenGL 3.3 / GLSL 330 and is primarily tested on
Apple Silicon.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import moderngl
import numpy as np

from oblique.core.errors import ObliqueError, add_warning, format_error
from oblique.core.frame import at_every_frame_end
from oblique.core.logger import warning
from oblique.core.paths import Stamp, file_stamp, resolve_asset_path
from oblique.core.shader_preprocessor import compile_error, preprocess_shader
from oblique.core.targets import DEFAULT_FORMAT, TargetPool

if TYPE_CHECKING:
    from oblique.modules.core.base_av_module import BaseAVModule, Uniforms


_VERTEX_SHADER = """
    #version 330
    in vec2 in_vert;
    in vec2 in_uv;
    out vec2 v_uv;
    void main() {
        v_uv = in_uv;
        gl_Position = vec4(in_vert, 0.0, 1.0);
    }
"""
_QUAD = np.array([-1, -1, 0, 0, 1, -1, 1, 0, -1, 1, 0, 1, 1, 1, 1, 1], dtype="f4")  # x, y, u, v


@dataclass
class ShaderCacheEntry:
    """A compiled shader, or the error of one that never compiled."""

    program: moderngl.Program | None
    vao: moderngl.VertexArray | None
    vbo: moderngl.Buffer | None
    source: str = ""  # with its includes expanded
    # The files of the last attempt to compile it, as they were just before it
    files: dict[str, Stamp | None] = field(default_factory=dict)
    error: ObliqueError | None = None  # set if there is no program


_shader_cache: dict[str, ShaderCacheEntry] = {}
_debug_mode = False
_ctx: moderngl.Context | None = None
_pool: TargetPool | None = None
# Open record_draws() lists: one (module class, shader path, uniform names) per module pass.
_draw_logs: list[list[tuple[str, str, frozenset[str]]]] = []


class PassUniforms(dict):
    """The uniforms of a pass that inherited some: only those in ``own`` are reported if the shader ignores them."""

    def __init__(self, values: dict[str, Any], own: set[str]) -> None:
        super().__init__(values)
        self.own = own


def set_debug_mode(enabled: bool) -> None:
    """Enable or disable debug checks for shader/uniform contracts."""
    global _debug_mode
    _debug_mode = enabled


def debug_mode() -> bool:
    """Whether the uniform checks are on."""
    return _debug_mode


@contextmanager
def record_draws() -> Iterator[list[tuple[str, str, frozenset[str]]]]:
    """List the module passes drawn inside the block. Uniform mismatches in it are collected, not logged."""
    draws: list[tuple[str, str, frozenset[str]]] = []
    _draw_logs.append(draws)
    try:
        yield draws
    finally:
        _draw_logs.pop()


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
    Set the context globally, with a target pool of its own.

    The pool of an earlier context is forgotten without GL calls, as that context may be gone.
    """
    global _ctx, _pool
    if ctx is not _ctx:
        _pool = TargetPool(ctx)
        _shader_cache.clear()  # programs of another context mean nothing in this one
    _ctx = ctx


def target_pool() -> TargetPool:
    """Return the render targets of the current context."""
    if _pool is None:
        raise RuntimeError("OpenGL Context not set")
    return _pool


def _end_pool_frame() -> None:
    if _pool is not None:
        _pool.end_frame()


at_every_frame_end(_end_pool_frame)


def cleanup_shader_cache() -> None:
    """Release all cached shader resources.

    Call this when shutting down the application to avoid leaking GPU resources.
    """
    for entry in _shader_cache.values():
        _release_shader_cache_entry(entry)
    _shader_cache.clear()


def drop_changed_shaders() -> None:
    """Release the cached shaders whose source, includes and all, differs from what was compiled.

    Those that did not compile are forgotten too. Call it between runs that share a context.
    """
    for path, entry in list(_shader_cache.items()):
        try:
            unchanged = entry.error is None and _source(path, {}) == entry.source
        except (OSError, ObliqueError):
            unchanged = False  # compiling it again reports what is wrong
        if not unchanged:
            _release_shader_cache_entry(_shader_cache.pop(path))


def shader_files() -> list[dict[str, Stamp | None]]:
    """For each shader in use, the files it was made from as they were then. Any thread may call this."""
    return [entry.files for entry in list(_shader_cache.values())]


def recompile_changed_shaders() -> tuple[int, list[ObliqueError]]:
    """Compile again the shaders with a file that has changed since they were last compiled.

    Returns how many there were, and the errors of those that failed. A shader that fails keeps its
    last good program, and is not tried again until one of its files changes. A file that is missing
    does not count as changed: an editor may be replacing it.
    """
    now: dict[str, Stamp | None] = {}
    count, errors = 0, []
    for path, entry in list(_shader_cache.items()):
        now.update({file: file_stamp(file) for file in entry.files if file not in now})
        if all(now[file] in (None, stamp) for file, stamp in entry.files.items()):
            continue
        count += 1
        assert _ctx is not None  # it compiled the entry
        new = _compile(_ctx, path)
        if new.error is not None:
            errors.append(new.error)
            if entry.program is not None:
                entry.files = new.files
                continue
        _release_shader_cache_entry(entry)
        _shader_cache[path] = new
    return count, errors


def failed_shader_files() -> dict[str, Stamp | None]:
    """The files of the shaders that never compiled, as they were when that was tried."""
    failed = [entry for entry in _shader_cache.values() if entry.error is not None]
    return {file: stamp for entry in failed for file, stamp in entry.files.items()}


def forget_failed_shaders() -> None:
    """Let the shaders that never compiled be tried again when they are next drawn with."""
    for path in [path for path, entry in _shader_cache.items() if entry.error is not None]:
        del _shader_cache[path]


def cleanup_texture_cache() -> None:
    """Release the target pool's textures and framebuffers, except those its ``create`` handed out.

    Must be called when the OpenGL context is about to be destroyed, while it is current.
    """
    if _pool is not None:
        _pool.release_all()


def _release_shader_cache_entry(entry: ShaderCacheEntry) -> None:
    """Safely release program, VAO and VBO resources from a cache entry."""
    for name, resource in (("VAO", entry.vao), ("VBO", entry.vbo), ("program", entry.program)):
        try:
            if resource is not None:
                resource.release()
        except Exception:
            warning(f"Failed to release {name}")


def _vertex_path(path: str) -> str | None:
    """The vertex shader of an instanced pass: the file of the same name ending in ``.vert``, if there is one."""
    vertex = Path(path).with_suffix(".vert")
    return str(vertex) if vertex.is_file() else None


def _source(path: str, files: dict[str, Stamp | None]) -> str:
    """The expanded source of the shader at *path*, after that of its vertex shader if it has its own."""
    vertex = _vertex_path(path)
    before = preprocess_shader(vertex, files).source if vertex else ""
    return before + preprocess_shader(path, files).source


def _compile(ctx: moderngl.Context, path: str) -> ShaderCacheEntry:
    """Compile the fragment shader at *path*. The entry holds the error if that fails."""
    files: dict[str, Stamp | None] = {}
    vertex_path = _vertex_path(path)
    try:
        vertex = preprocess_shader(vertex_path, files) if vertex_path else None
        shader = preprocess_shader(path, files)
        try:
            program = ctx.program(
                vertex_shader=vertex.source if vertex else _VERTEX_SHADER, fragment_shader=shader.source
            )
        except moderngl.Error as exc:
            at_fault = vertex if vertex and "vertex_shader" in str(exc) else shader
            raise compile_error(str(exc), at_fault) from exc
    except (ObliqueError, OSError, UnicodeError) as exc:
        if not isinstance(exc, ObliqueError):  # the file went away, or holds something else than text
            exc = ObliqueError("SHADER_COMPILE", f"Shader '{path}' could not be read: {exc}", "", path)
        return ShaderCacheEntry(None, None, None, files=files, error=exc)
    if vertex:  # it makes its corners from gl_VertexID and gl_InstanceID
        return ShaderCacheEntry(program, ctx.vertex_array(program, []), None, vertex.source + shader.source, files)
    vbo = ctx.buffer(_QUAD.tobytes())
    vao = ctx.simple_vertex_array(program, vbo, "in_vert", "in_uv")
    return ShaderCacheEntry(program, vao, vbo, shader.source, files)


def _shader(ctx: moderngl.Context, path: str) -> ShaderCacheEntry:
    """The compiled shader at *path*, from the cache after the first time.

    Raises :class:`~oblique.core.errors.ObliqueError` if it does not compile, again without another
    attempt until :func:`recompile_changed_shaders` finds a change.
    """
    entry = _shader_cache.get(path)
    if entry is None:
        entry = _shader_cache[path] = _compile(ctx, path)
    if entry.error is not None:
        raise entry.error.with_traceback(None)
    return entry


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
    if not _draw_logs:  # whoever records the draws reports the mismatches itself
        warning(format_error(diagnostic, "warning"))


def render_fullscreen_quad(  # noqa: C901
    ctx: moderngl.Context,
    frag_shader_path: str,
    uniforms: dict[str, Any],
    module_name: str | None = None,
    own: set[str] | None = None,
    instances: int | None = None,
    brightest: bool = False,
) -> tuple[moderngl.Program, moderngl.VertexArray, moderngl.Buffer | None]:
    """Draw a fullscreen quad with a stock vertex shader.

    The fragment shader is compiled and paired with a minimal vertex shader that
    outputs a fullscreen triangle strip—mirroring Shadertoy where all creative
    logic lives in the fragment shader.  Compiled programs and buffers are
    cached for reuse.

    With *instances*, the shader's own vertex shader (the ``.vert`` file beside it) places that many
    four-cornered strips. Their light adds up, or with *brightest* a pixel shows the strongest.

    Returns
    -------
    tuple
        ``(program, vao, vbo)`` for optional manual management.
    """
    resolved_path = str(resolve_asset_path(frag_shader_path))
    entry = _shader(ctx, resolved_path)
    program, vao, vbo = entry.program, entry.vao, entry.vbo
    assert program is not None and vao is not None

    if _debug_mode:
        shader_uniforms = _program_binding_names(program)
        provided_uniforms = {str(name) for name in uniforms}
        extra = provided_uniforms - shader_uniforms
        missing = shader_uniforms - provided_uniforms - {"in_vert", "in_uv", "gl_InstanceID", "gl_VertexID"}
        extra.discard("u_resolution")  # offered to every shader
        if own is not None:  # the rest was inherited, and the shader may ignore it
            extra &= own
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

    if instances is None:
        vao.render(moderngl.TRIANGLE_STRIP)
        return program, vao, vbo
    ctx.enable(moderngl.BLEND)
    ctx.blend_func = moderngl.ONE, moderngl.ONE
    ctx.blend_equation = moderngl.MAX if brightest else moderngl.FUNC_ADD
    try:
        vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=instances)
    finally:
        ctx.blend_equation = moderngl.FUNC_ADD
        ctx.blend_func = moderngl.DEFAULT_BLENDING
        ctx.disable(moderngl.BLEND)
    return program, vao, vbo


def _restore_framebuffer(ctx: "moderngl.Context", previous: "moderngl.Framebuffer | None") -> None:
    """Bind the window, or whatever was bound before a pass, again."""
    if previous is None:
        ctx.fbo = None  # a standalone context with nothing bound: remember no target, which may be released
    else:
        previous.use()


def render_to_texture(
    module: "BaseAVModule",
    width: int,
    height: int,
    frag_shader_path: str,
    uniforms: "Uniforms",
    filter: int = moderngl.NEAREST,
    slot: str | None = None,
    fmt: str = DEFAULT_FORMAT,
    instances: int | None = None,
    brightest: bool = False,
) -> moderngl.Texture:
    """Render a module pass to an off‑screen texture.

    Used by modules to build feedback chains, ping‑pong buffers and other
    intermediate passes. Each pass uses the same stock vertex shader as
    :func:`render_fullscreen_quad`.

    Without *slot* the texture is leased until the frame ends. With one it is the
    target *module* keeps under that name, for reading in a later frame.
    *fmt* is the texture format: ``rgba8``, ``rgba16f`` or ``rgba32f``.
    *instances* and *brightest* are for a pass with a vertex shader; see :func:`render_fullscreen_quad`.
    The framebuffer bound before the call is bound again afterwards.
    """
    if _ctx is None:
        raise RuntimeError("OpenGL Context not set")

    if slot is None:
        target = target_pool().acquire(width, height, fmt, filter)
    else:
        target = target_pool().acquire_persistent(module.uid, slot, width, height, fmt, filter)

    previous = _ctx.fbo
    try:
        target.fbo.use()
        _ctx.viewport = (0, 0, width, height)
        _ctx.clear(0.0, 0.0, 0.0, 1.0 if instances is None else 0.0)

        for draws in _draw_logs:
            draws.append((type(module).__name__, str(resolve_asset_path(frag_shader_path)), frozenset(uniforms)))

        # Render the shader to the texture
        own = uniforms.own if isinstance(uniforms, PassUniforms) else None
        render_fullscreen_quad(_ctx, frag_shader_path, dict(uniforms), type(module).__name__, own, instances, brightest)
    finally:
        _restore_framebuffer(_ctx, previous)

    return target.texture


def blend_textures(
    width: int,
    height: int,
    tex0: moderngl.Texture,
    tex1: moderngl.Texture,
    blend_shader_path: str,
) -> moderngl.Texture:
    """
    Blend two textures using the specified blend shader into a texture leased until the frame ends.
    """
    if _ctx is None:
        raise RuntimeError("OpenGL Context not set")

    ctx = _ctx
    target = target_pool().acquire(width, height, DEFAULT_FORMAT, moderngl.NEAREST)
    previous = ctx.fbo
    try:
        target.fbo.use()
        ctx.viewport = (0, 0, width, height)
        ctx.clear(0.0, 0.0, 0.0, 1.0)

        entry = _shader(ctx, blend_shader_path)
        program, vao = entry.program, entry.vao
        assert program is not None and vao is not None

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
        _restore_framebuffer(ctx, previous)

    return target.texture
