"""Headless rendering for Oblique.

Renders patches to images or video without a display or GLFW window.  Uses a
standalone ModernGL context (CGL on macOS, EGL on Linux; see
:mod:`oblique.core.gl_context`) so the full shader pipeline runs but no window ever
appears.

The audio moves with the picture: before each frame at time ``t`` the patch's audio is
advanced to ``t``. A sequence or video starts at its first frame with no run-up. A single
frame at ``t`` is the last frame of a run at 30 fps over the ``warmup`` seconds before
it, so feedback trails and analysis are in the right state.

Typical agent workflow::

    from oblique.core.headless_renderer import HeadlessRenderer
    from projects.demo.demo_audio_file import oblique_patch

    with HeadlessRenderer(oblique_patch, 800, 600, audio="test:groove") as r:
        r.render_to_file(30.0, "/tmp/frame.png")
        r.render_sequence([0.0, 1 / 30], "/tmp/frames/")
        print(r.inspect(30.0))

CLI equivalent::

    oblique render projects.demo.demo_audio_file --t 30 --audio test:groove --output /tmp/frame.png
"""

from __future__ import annotations

import math
import shutil
import subprocess
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import moderngl
import numpy as np
from PIL import Image

from oblique.core.errors import CliError, ExitCode
from oblique.core.frame import FrameClock, FrameContext, begin_frame, end_frame, frame_count, frame_times
from oblique.core.frame_analysis import analyze_frame, analyze_temporal
from oblique.core.gl_context import create_headless_context
from oblique.core.logger import info
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.renderer import cleanup_last_good_cache, cleanup_shader_cache, cleanup_texture_cache, set_ctx
from oblique.inputs.audio.sources import SUPPORTED_FORMATS, AudioDeviceError, override
from oblique.inputs.audio.testsignals import ensure_test_audio

PatchFactory = Callable[[int, int], ObliquePatch]

DEFAULT_WARMUP = 2.0  # seconds rendered before a single frame
SINGLE_FRAME_FPS = 30  # frame rate of that run-up
_INSPECT_AUDIO_SECONDS = 0.05
_NO_CARD_HINT = "Render it with a test signal instead: --audio test:groove."


def resolve_audio(source: str) -> str | None:
    """Return the file that the audio source string *source* names, or ``None`` for ``patch``.

    Raises :class:`~oblique.core.errors.CliError` for a string that cannot be rendered offline.
    """
    if source == "patch":
        return None
    hint = "Use test:<groove|click120|silence|sweep>, an audio file path, or 'patch'."
    if source.startswith("device:"):
        raise CliError("An offline render cannot use a live device.", hint, ExitCode.USAGE)
    if source.startswith("test:"):
        try:
            return str(ensure_test_audio(source.removeprefix("test:")))
        except ValueError as exc:
            raise CliError(str(exc), hint, ExitCode.USAGE) from exc
    path = Path(source).expanduser()
    if path.suffix.lower() not in SUPPORTED_FORMATS:
        raise CliError(f"Unknown audio source '{source}'.", hint, ExitCode.USAGE)
    if not path.is_file():
        raise CliError(f"No audio file at '{source}'.", hint, ExitCode.IO)
    return str(path.resolve())


class HeadlessRenderer:
    """Render an :class:`~oblique.core.oblique_patch.ObliquePatch` to images or video without a display.

    Parameters
    ----------
    patch:
        A patch, or a ``(width, height) -> ObliquePatch`` factory. With a factory, every single
        frame and every sequence starts from a newly built patch. A patch instance keeps its
        state, such as feedback trails, from one call to the next.
    width:
        Render width in pixels.
    height:
        Render height in pixels.
    audio:
        An audio source string that replaces the patch's file and device inputs: ``test:<name>``
        or a file path. Needs a factory. ``patch`` (the default) leaves the patch's own.
    warmup:
        Seconds rendered before a single frame, never reaching back past time zero.
    """

    def __init__(
        self,
        patch: ObliquePatch | PatchFactory,
        width: int,
        height: int,
        audio: str = "patch",
        warmup: float = DEFAULT_WARMUP,
    ) -> None:
        if not warmup >= 0:
            raise ValueError(f"warmup must be >= 0, got {warmup}.")
        self.width = width
        self.height = height
        self.warmup = warmup
        self._factory: PatchFactory | None = patch if callable(patch) else None
        self._audio_file = resolve_audio(audio)
        if self._audio_file is not None and self._factory is None:
            raise ValueError("audio= needs a patch factory, as a built patch has already opened its audio.")
        self.patch: ObliquePatch = self._build() if self._factory else patch
        self._used = False  # the patch has rendered a frame
        self._started_audio: object = None
        self._clock = FrameClock(fps=60, mode="offline")

        self.ctx: moderngl.Context = create_headless_context()
        set_ctx(self.ctx)

    def _build(self) -> ObliquePatch:
        try:
            with override(self._audio_file):
                return self._factory(self.width, self.height)
        except AudioDeviceError as exc:
            raise CliError(str(exc), _NO_CARD_HINT, ExitCode.DEVICE) from exc

    # ------------------------------------------------------------------
    # Core rendering
    # ------------------------------------------------------------------

    def _new_run(self) -> None:
        """Forget earlier frames, as far as the patch can be rebuilt."""
        if self._factory is not None and self._used:
            cleanup_texture_cache()
            self.patch = self._build()
            self._used = False

    def _advance_audio(self, t: float) -> None:
        audio = self.patch.audio_output
        if audio is None:
            return
        if audio is not self._started_audio:
            if audio.is_live:
                raise CliError("An offline render cannot use a live device.", _NO_CARD_HINT, ExitCode.DEVICE)
            audio.start()  # rewinds, so once and before the first advance
            self._started_audio = audio
        audio.advance_to(t)

    @contextmanager
    def _frame(self, context: FrameContext) -> Iterator[None]:
        self._advance_audio(context.t)
        self._used = True
        begin_frame(context)
        try:
            yield
        finally:
            end_frame()

    @contextmanager
    def open_frame(self, t: float) -> Iterator[None]:
        """Hold the next frame of this renderer open, for tools that tick and render the patch themselves."""
        with self._frame(self._clock.advance(t, audio_time=t)):
            yield

    def _draw(self, t: float) -> moderngl.Texture:
        return self.patch.tick(t).render_texture(self.ctx, self.width, self.height, t)

    def _pixels(self, texture: moderngl.Texture) -> np.ndarray:
        arr = np.frombuffer(texture.read(), dtype=np.float32).reshape(self.height, self.width, 4)
        return arr[::-1].copy()  # flip Y: OpenGL origin is bottom-left

    def _step(self, index: int, t: float, fps: float, read: bool = True) -> np.ndarray | None:
        """Render frame *index* of a run at *fps*. Every sequence and single frame goes through here."""
        context = FrameContext(index=index, t=t, dt=1.0 / fps, fps=fps, audio_time=t, seed=0, mode="offline")
        with self._frame(context):
            texture = self._draw(t)
            return self._pixels(texture) if read else None

    def render_frame(self, t: float) -> np.ndarray:
        """Render the next frame and return an RGBA float32 array shaped ``(H, W, 4)``.

        Pixel values are in ``[0, 1]``.  The array is already Y-flipped so the
        top row of the image is index 0 (Pillow / standard convention).

        This is the raw primitive: there is no warm-up and the patch keeps its state.
        """
        with self.open_frame(t):
            return self._pixels(self._draw(t))

    def iter_frames(self, times: Iterable[float], fps: float = SINGLE_FRAME_FPS) -> Iterator[np.ndarray]:
        """Render the frames of a sequence at *times*, one per step, as :meth:`render_frame` returns them.

        *fps* sets each frame's ``dt``; *times* should be spaced to match.
        """
        self._new_run()
        for index, t in enumerate(times):
            yield self._step(index, t, fps)

    def render_single(self, t: float) -> np.ndarray:
        """Render the frame at *t*, after the warm-up that leads to it."""
        self._new_run()
        span = max(0.0, min(t, self.warmup))
        count = math.floor(span * SINGLE_FRAME_FPS + 1e-9) + 1
        times = frame_times(t - (count - 1) / SINGLE_FRAME_FPS, count - 1, SINGLE_FRAME_FPS)
        for index, earlier in enumerate(times):
            self._step(index, earlier, SINGLE_FRAME_FPS, read=False)
        return self._step(count - 1, t, SINGLE_FRAME_FPS)

    def render_to_image(self, t: float) -> Image.Image:
        """Render the frame at *t* (see :meth:`render_single`) as a :class:`PIL.Image.Image` (RGBA)."""
        return _to_image(self.render_single(t))

    def render_to_file(self, t: float, path: str) -> None:
        """Render the frame at *t* and save it to *path*.

        The format is inferred from the file extension (.png, .jpg, etc.).
        """
        self.render_to_image(t).save(path)
        info(f"[headless] Saved frame t={t:.3f}s → {path}")

    # ------------------------------------------------------------------
    # Multi-frame
    # ------------------------------------------------------------------

    def render_sequence(self, times: list[float], output_dir: str, fps: float = SINGLE_FRAME_FPS) -> list[str]:
        """Render one PNG per entry in *times* into *output_dir*, as one run at *fps*.

        Files are named ``frame_NNNN.png`` with zero-padded indices.

        Returns a list of the written file paths.
        """
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        pad = max(4, len(str(len(times))))
        paths: list[str] = []
        for i, arr in enumerate(self.iter_frames(times, fps)):
            dest = str(out / f"frame_{i:0{pad}d}.png")
            _to_image(arr).save(dest)
            paths.append(dest)

        info(f"[headless] Wrote {len(paths)} frames to {output_dir}")
        return paths

    def render_video(
        self,
        start_t: float,
        end_t: float,
        fps: int,
        output_path: str,
    ) -> None:
        """Render a video between *start_t* and *end_t* at *fps* frames per second.

        Requires ``ffmpeg`` to be available on PATH.  Raises :class:`RuntimeError`
        if it is not found.  The output format is inferred from the extension
        (.mp4, .mov, etc.) — H.264 is used for mp4/mov, palette-based encoding
        for .gif.

        Parameters
        ----------
        start_t:
            Start time in seconds.
        end_t:
            End time in seconds (exclusive).
        fps:
            Frames per second.
        output_path:
            Destination file path.
        """
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg not found on PATH. Install it to use render_video().")

        times = frame_times(start_t, frame_count(end_t - start_t, fps), fps)

        ext = Path(output_path).suffix.lower()
        if ext == ".gif":
            self._render_gif(times, fps, output_path)
        else:
            self._render_ffmpeg(times, fps, output_path)

    def _render_ffmpeg(self, times: list[float], fps: int, output_path: str) -> None:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "fast",
            output_path,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        assert proc.stdin is not None
        try:
            for arr in self.iter_frames(times, fps):
                rgb = (np.clip(arr[:, :, :3], 0.0, 1.0) * 255).astype(np.uint8)
                proc.stdin.write(rgb.tobytes())
        finally:
            proc.stdin.close()
            proc.wait()

        info(f"[headless] Video written → {output_path} ({len(times)} frames @ {fps} fps)")

    def _render_gif(self, times: list[float], fps: int, output_path: str) -> None:
        frames = [_to_image(arr).convert("RGB") for arr in self.iter_frames(times, fps)]
        duration_ms = max(1, 1000 // fps)
        frames[0].save(
            output_path,
            save_all=True,
            append_images=frames[1:],
            loop=0,
            duration=duration_ms,
        )
        info(f"[headless] GIF written → {output_path} ({len(frames)} frames)")

    # ------------------------------------------------------------------
    # Inspection
    # ------------------------------------------------------------------

    def inspect(self, t: float) -> dict:
        """Return rich visual statistics for the frame at time *t*.

        Useful for an AI agent to detect blank or broken output without
        loading the image file.

        Returns
        -------
        dict with keys:
            ``width`` and ``height``, the keys returned by
            :func:`oblique.core.frame_analysis.analyze_frame`, and ``audio_rms`` and
            ``audio_peak`` of the 50 ms of audio before *t* (``None`` without audio).
        """
        arr = self.render_single(t)
        return {
            "width": self.width,
            "height": self.height,
            **analyze_frame(arr),
            **self._audio_stats(t),
        }

    def inspect_sequence(self, times: list[float], fps: float = SINGLE_FRAME_FPS) -> dict:
        """Render a sequence and return frame + temporal analysis metrics.

        The frame and audio metrics are those of the last frame.
        """
        if not times:
            raise ValueError("inspect_sequence requires at least one time sample.")

        frames = list(self.iter_frames(times, fps))
        return {
            "width": self.width,
            "height": self.height,
            **analyze_frame(frames[-1]),
            **analyze_temporal(frames),
            **self._audio_stats(times[-1]),
        }

    def _audio_stats(self, t: float) -> dict[str, float | None]:
        audio = self.patch.audio_output
        if audio is None:
            return {"audio_rms": None, "audio_peak": None}
        samples = audio.timeline.read_between(t - _INSPECT_AUDIO_SECONDS, t).astype(np.float64)
        if samples.size == 0:
            return {"audio_rms": 0.0, "audio_peak": 0.0}
        return {"audio_rms": float(np.sqrt(np.mean(samples**2))), "audio_peak": float(np.abs(samples).max())}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Release GPU resources."""
        cleanup_shader_cache()
        cleanup_last_good_cache()
        cleanup_texture_cache()
        self.ctx.release()

    def __enter__(self) -> "HeadlessRenderer":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _to_image(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0.0, 1.0) * 255).astype(np.uint8))
