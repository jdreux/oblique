"""One GL context and one set of compiled shaders, shared by every tool call inside :func:`session`."""

from __future__ import annotations

import gc
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from oblique.core.errors import ObliqueError, add_warning
from oblique.toolkit.results import ImagePath

if TYPE_CHECKING:
    import moderngl
    import numpy as np

    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.core.oblique_patch import ObliquePatch

OUTPUT_ROOT = Path(".oblique/out")


class Session:
    """Owns the context. It is made on first use, so tools that draw nothing need no GPU."""

    def __init__(self) -> None:
        self._ctx: moderngl.Context | None = None

    def context(self) -> moderngl.Context:
        """Return the context, made current and ready for another patch.

        Shaders whose source changed since they were compiled are dropped, and so is the fallback
        to the last version that compiled: a tool must report a broken shader, not hide it.
        """
        from oblique.core import renderer
        from oblique.core.gl_context import create_headless_context
        from oblique.core.targets import PoolStats

        if self._ctx is None:
            self._ctx = create_headless_context()
            self._ctx.gc_mode = "context_gc"  # objects of finished patches wait for _collect()
        else:
            self._ctx.__enter__()  # current again, in case another context was made since
            renderer.drop_changed_shaders()
            self._collect()
        renderer.set_ctx(self._ctx)
        renderer.target_pool().release_dead_owners()
        renderer.target_pool().stats = PoolStats()  # everything is released, so count the next patch alone
        return self._ctx

    def _collect(self) -> None:
        """Free the GL objects of finished patches. Context.gc() fails on those already released."""
        gc.collect()  # a patch and its modules refer to each other
        while self._ctx.objects:
            item = self._ctx.objects.popleft()
            if hasattr(item, "release"):
                item.release()

    def close(self) -> None:
        if self._ctx is None:
            return
        from oblique.core import renderer

        self._ctx.__enter__()
        renderer.cleanup_shader_cache()
        self._collect()
        self._ctx.release()
        self._ctx = None


_current: Session | None = None


@contextmanager
def session() -> Iterator[Session]:
    """Share one headless GL context and its compiled shaders between the tool calls inside.

    Inside another session this joins it. A tool called outside a session opens its own. Call the
    tools of a session from the thread that opened it, as a GL context belongs to one thread.
    """
    global _current
    if _current is not None:
        yield _current
        return
    _current = Session()
    try:
        yield _current
    finally:
        _current.close()
        _current = None


@contextmanager
def open_renderer(
    patch: str,
    *,
    width: int,
    height: int,
    audio: str = "patch",
    seed: int = 0,
    warmup: float = 0.0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
) -> Iterator[HeadlessRenderer]:
    """Open the patch reference *patch* for rendering in the current session.

    Every tool that renders goes through here. The patch is read from disk again, so an edit
    between two calls is seen. Open one renderer at a time. An error in the patch while it ticks
    or renders is raised as an :class:`~oblique.core.errors.ObliqueError`.

    *set* and *params* (a JSON file) are values for the patch, by key. They hold for every run of the
    renderer. Its store of values is ``renderer.runner.store``. *preset* names a preset of the patch,
    whose values are set first; the keys it has that the patch lacks are ``renderer.preset_unknown``.
    *scene* is the scene every run starts on, instead of the initial one; its own preset comes before
    *preset*.
    """
    if width < 1 or height < 1:
        raise ObliqueError("USAGE_ERROR", f"The size must be at least 1x1, got {width}x{height}.")
    if not warmup >= 0:
        raise ObliqueError("USAGE_ERROR", f"warmup must be >= 0, got {warmup}.")

    from oblique.core.headless_renderer import HeadlessRenderer
    from oblique.core.param_store import ParamStore, merge_values, use_store
    from oblique.core.patch_loader import load_patch, unload_patch
    from oblique.core.presets import load_preset, unknown_keys_warning
    from oblique.core.scenes import load_scene_preset

    values = merge_values(set, params)
    store = ParamStore()

    patch_files: list[Path] = []

    def build(width: int, height: int) -> ObliquePatch:
        with store.rebuild():
            loaded = load_patch(patch, width, height)
        patch_files.append(loaded.file)
        return loaded.patch

    unload_patch(patch)
    with session() as current, use_store(store):
        with HeadlessRenderer(
            build, width, height, audio=audio, warmup=warmup, seed=seed, context=current.context
        ) as renderer:
            renderer.runner.store = store
            if scene is not None:
                renderer.runner.start_scene(scene)
            if renderer.runner.scene is not None:
                load_scene_preset(renderer.patch, renderer.runner.scene, store)
            if preset is not None:
                done = load_preset(patch_files[0], preset, store)
                renderer.preset_unknown = done.unknown
                if done.unknown:
                    add_warning(unknown_keys_warning(done))
            store.apply(values)
            yield renderer


def output_folder(tool: str, out_dir: str | None) -> Path:
    """The absolute folder for the files of one call, created: *out_dir*, or a new run folder."""
    run = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    folder = Path(out_dir).expanduser() if out_dir else OUTPUT_ROOT / tool / run
    return _make(folder.resolve())


def output_file(tool: str, out_dir: str | None, name: str, output: str | None = None) -> Path:
    """The absolute path for one file: *output* if given, else *name* in :func:`output_folder`."""
    if not output:
        return output_folder(tool, out_dir) / name
    path = Path(output).expanduser().resolve()
    _make(path.parent)
    return path


def _make(folder: Path) -> Path:
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot create '{folder}': {exc}", "Choose a writable path.") from exc
    return folder


def save_image(pixels: np.ndarray, path: Path) -> ImagePath:
    """Write a rendered frame, ``(H, W, 4)`` floats from 0 to 1, as the image format *path* ends in."""
    import numpy as np
    from PIL import Image

    image = Image.fromarray((np.clip(pixels, 0.0, 1.0) * 255).astype(np.uint8))
    if path.suffix.lower() in (".jpg", ".jpeg"):
        image = image.convert("RGB")
    try:
        image.save(path)
    except ValueError as exc:
        hint = "Use .png, or give a duration for a video."
        raise ObliqueError("USAGE_ERROR", f"'{path.name}' does not name an image format.", hint) from exc
    except OSError as exc:
        raise ObliqueError("EXPORT_FAILED", f"Cannot write '{path}': {exc}", "Choose a writable path.") from exc
    return ImagePath(path)
