import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

import pytest

from oblique.core.paths import resolve_asset_path
from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.usefixtures("stubbed_deps")


def test_set_debug_mode_and_ctx():
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")

    ctx = object()
    renderer.set_debug_mode(True)
    assert renderer._debug_mode is True
    renderer.set_ctx(ctx)  # type: ignore[arg-type]
    assert renderer._ctx is ctx


def test_cleanup_shader_cache():
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")

    released = {"program": False, "vao": False, "vbo": False}

    class Dummy:
        def __init__(self, key):
            self.key = key

        def release(self):
            released[self.key] = True

    renderer._shader_cache["test"] = renderer.ShaderCacheEntry(Dummy("program"), Dummy("vao"), Dummy("vbo"))
    renderer.cleanup_shader_cache()
    assert renderer._shader_cache == {}
    assert all(released.values())


def test_render_to_texture_requires_ctx():
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    renderer._ctx = None
    with pytest.raises(RuntimeError):
        renderer.render_to_texture(
            object(),
            1,
            1,
            str(resolve_asset_path("shaders/passthrough.frag")),
            {},
            0,
        )


def test_blend_textures_requires_ctx():
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    renderer._ctx = None
    tex = moderngl.Texture()
    with pytest.raises(RuntimeError):
        renderer.blend_textures(
            1,
            1,
            tex,
            tex,
            str(resolve_asset_path("shaders/additive-blend.frag")),
        )


def test_render_fullscreen_quad_caches():
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    ctx = moderngl.create_context()
    shader_path = str(resolve_asset_path("shaders/passthrough.frag"))
    renderer._shader_cache.clear()
    renderer.render_fullscreen_quad(ctx, shader_path, {})
    assert shader_path in renderer._shader_cache
    renderer.render_fullscreen_quad(ctx, shader_path, {})
    assert len(renderer._shader_cache) == 1


@pytest.fixture
def shader(tmp_path):
    """A renderer on a fake context, and a file with a shader that it has drawn with."""
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    renderer.set_ctx(moderngl.create_context())
    file = tmp_path / "temp.frag"
    file.write_text((ROOT / "oblique/shaders" / "passthrough.frag").read_text())
    renderer.render_fullscreen_quad(renderer._ctx, str(file), {})
    return renderer, file


def test_only_a_changed_shader_is_recompiled(shader):
    renderer, file = shader
    first = renderer._shader_cache[str(file)].program
    assert renderer.recompile_changed_shaders() == (0, [])

    file.write_text(file.read_text() + "\n// mod")
    renderer.render_fullscreen_quad(renderer._ctx, str(file), {})
    assert renderer._shader_cache[str(file)].program is first  # drawing alone does not look at the file
    assert renderer.recompile_changed_shaders() == (1, [])
    assert renderer._shader_cache[str(file)].program is not first


def test_a_shader_that_fails_keeps_its_last_good_program_until_it_changes_again(shader, monkeypatch):
    renderer, file = shader
    import moderngl

    good = renderer._shader_cache[str(file)].program
    attempts = []

    def broken_program(*args, **kwargs):
        attempts.append(1)
        raise moderngl.Error("compile error")

    working = renderer._ctx.program
    monkeypatch.setattr(renderer._ctx, "program", broken_program)
    file.write_text(file.read_text() + "\n// changed")

    count, errors = renderer.recompile_changed_shaders()
    assert (count, [failure.code for failure in errors]) == (1, ["SHADER_COMPILE"])
    for _ in range(3):
        program, _, _ = renderer.render_fullscreen_quad(renderer._ctx, str(file), {})
        assert program is good
    assert renderer.recompile_changed_shaders() == (0, [])
    assert len(attempts) == 1

    monkeypatch.setattr(renderer._ctx, "program", working)
    file.write_text(file.read_text() + " again")
    assert renderer.recompile_changed_shaders() == (1, [])
    assert renderer._shader_cache[str(file)].program is not good


def test_a_missing_shader_is_left_alone_until_it_is_back(shader):
    renderer, file = shader
    source = file.read_text()
    file.unlink()
    assert renderer.recompile_changed_shaders() == (0, [])
    renderer.render_fullscreen_quad(renderer._ctx, str(file), {})
    file.write_text(source)
    assert renderer.recompile_changed_shaders() == (1, [])


def test_shader_compile_error_raises_without_fallback(tmp_path, monkeypatch):
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    ctx = moderngl.create_context()
    shader_src = (ROOT / "oblique/shaders" / "passthrough.frag").read_text()
    shader_file = tmp_path / "temp.frag"
    shader_file.write_text(shader_src)

    renderer._shader_cache.clear()

    def broken_program(*args, **kwargs):
        raise moderngl.Error("compile error")

    monkeypatch.setattr(ctx, "program", broken_program)

    with pytest.raises(renderer.ObliqueError) as err:
        renderer.render_fullscreen_quad(ctx, str(shader_file), {})
    assert err.value.code == "SHADER_COMPILE"

    # Drawing with it again raises the same error without compiling again.
    monkeypatch.setattr(ctx, "program", lambda **kwargs: pytest.fail("compiled again"))
    with pytest.raises(renderer.ObliqueError) as again:
        renderer.render_fullscreen_quad(ctx, str(shader_file), {})
    assert again.value is err.value


def test_debug_mode_logs_uniform_contract_mismatches(tmp_path, monkeypatch):
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    ctx = moderngl.create_context()
    shader_src = (ROOT / "oblique/shaders" / "passthrough.frag").read_text()
    shader_file = tmp_path / "debug_mismatch.frag"
    shader_file.write_text(shader_src)

    class DummyProgram(dict):
        def __iter__(self):
            return iter(["u_brightness", "u_resolution", "in_vert", "in_uv"])

        def release(self):
            return None

    monkeypatch.setattr(
        ctx,
        "program",
        lambda *args, **kwargs: DummyProgram({"u_brightness": None, "u_resolution": None}),
    )

    warnings: list[str] = []
    monkeypatch.setattr(renderer, "warning", lambda message: warnings.append(message))

    renderer._shader_cache.clear()
    renderer.set_debug_mode(True)
    renderer.render_fullscreen_quad(
        ctx,
        str(shader_file),
        {"u_brightnes": 0.5, "u_resolution": (1, 1)},
    )

    assert any("Python provides but shader ignores" in message for message in warnings)
    assert any("Shader expects but Python doesn't provide" in message for message in warnings)


def test_render_fullscreen_quad_preserves_input_texture_filter(monkeypatch):
    renderer = load_module("oblique.core.renderer", ROOT / "oblique/core" / "renderer.py")
    import moderngl

    ctx = moderngl.create_context()

    class DummyProgram(dict):
        def release(self):
            return None

    monkeypatch.setattr(
        ctx,
        "program",
        lambda *args, **kwargs: DummyProgram({"u_texture": None, "u_time": None, "u_resolution": None}),
    )

    texture = moderngl.Texture()
    texture.filter = ("custom", "custom")

    renderer._shader_cache.clear()
    shader_path = str(resolve_asset_path("shaders/passthrough.frag"))
    renderer.render_fullscreen_quad(
        ctx,
        shader_path,
        {"u_texture": texture, "u_time": 0.0, "u_resolution": (1, 1)},
    )

    assert texture.filter == ("custom", "custom")
