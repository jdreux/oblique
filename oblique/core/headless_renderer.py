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
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import moderngl
import numpy as np
import soundfile as sf
from PIL import Image

from oblique.core.errors import CliError, ExitCode, media_not_found
from oblique.core.frame import frame_count, frame_times
from oblique.core.frame_analysis import analyze_frame, analyze_temporal
from oblique.core.gl_context import create_headless_context
from oblique.core.logger import info, warning
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.renderer import cleanup_shader_cache, cleanup_texture_cache, set_ctx
from oblique.core.runner import FrameRunner, OfflineClock, StepResult
from oblique.core.targets import read_pixels
from oblique.inputs.audio.sources import SUPPORTED_FORMATS, AudioDeviceError, override
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.inputs.audio.timeline import sample_index

PatchFactory = Callable[[int, int], ObliquePatch]

DEFAULT_WARMUP = 2.0  # seconds rendered before a single frame
SINGLE_FRAME_FPS = 30  # frame rate of that run-up
_STEP_FPS = 60  # nominal frame rate of step() and render_frame()
_INSPECT_AUDIO_SECONDS = 0.05
_NO_CARD_HINT = "Render it with a test signal instead: --audio test:groove."


def resolve_audio(source: str) -> str | None:
    """Return the file that the audio source string *source* names, or ``None`` for ``patch``.

    Raises :class:`~oblique.core.errors.CliError` for a string that cannot be rendered offline.
    """
    if source == "patch":
        return None
    hint = "Use test:<groove|phrases|click120|silence|sweep>, an audio file path, or 'patch'."
    if source.startswith("device:"):
        raise CliError("An offline render cannot use a live device.", hint, ExitCode.USAGE, "AUDIO_SOURCE_INVALID")
    if source.startswith("test:"):
        try:
            return str(ensure_test_audio(source.removeprefix("test:")))
        except ValueError as exc:
            raise CliError(str(exc), hint, ExitCode.USAGE, "AUDIO_SOURCE_INVALID") from exc
    path = Path(source).expanduser()
    if path.suffix.lower() not in SUPPORTED_FORMATS:
        raise CliError(f"Unknown audio source '{source}'.", hint, ExitCode.USAGE, "AUDIO_SOURCE_INVALID")
    if not path.is_file():
        missing = media_not_found("Audio", source, [path.resolve()])
        raise CliError(missing.message, missing.hint, ExitCode.IO, missing.code)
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
    seed:
        Seed of the patch's random numbers.
    context:
        Called for the GL context once the patch is built. Whoever made that context keeps it: closing
        this renderer then leaves the context and its compiled shaders alone. By default the renderer
        makes its own and releases both.
    """

    def __init__(
        self,
        patch: ObliquePatch | PatchFactory,
        width: int,
        height: int,
        audio: str = "patch",
        warmup: float = DEFAULT_WARMUP,
        seed: int = 0,
        context: Callable[[], moderngl.Context] | None = None,
    ) -> None:
        if not warmup >= 0:
            raise ValueError(f"warmup must be >= 0, got {warmup}.")
        self.width = width
        self.height = height
        self.warmup = warmup
        self.seed = seed
        self.preset_unknown: list[str] = []  # keys of an applied preset that the patch lacks
        self._factory: PatchFactory | None = patch if callable(patch) else None
        self._audio_file = resolve_audio(audio)
        if self._audio_file is not None and self._factory is None:
            raise ValueError("audio= needs a patch factory, as a built patch has already opened its audio.")
        first_patch: ObliquePatch = self._build() if self._factory else patch
        self._used = False  # the patch has rendered a frame
        self._started_audio: object = None

        self._owns_context = context is None
        self.ctx: moderngl.Context = create_headless_context() if context is None else context()
        set_ctx(self.ctx)
        self._clock = OfflineClock(0.0, _STEP_FPS)
        self._last_t: float | None = None  # time of the frame before, in this run
        self.runner = FrameRunner(
            first_patch, self._clock, seed=seed, mode="offline", ctx=self.ctx, size=(width, height)
        )

    @property
    def patch(self) -> ObliquePatch:
        return self.runner.patch

    @patch.setter
    def patch(self, patch: ObliquePatch) -> None:
        self.runner.patch = patch

    def _build(self) -> ObliquePatch:
        try:
            with override(self._audio_file):
                return self._factory(self.width, self.height)
        except AudioDeviceError as exc:
            raise CliError(str(exc), _NO_CARD_HINT, ExitCode.DEVICE) from exc

    # ------------------------------------------------------------------
    # Core rendering
    # ------------------------------------------------------------------

    def _new_run(self, fps: float) -> None:
        """Start again at frame 0, forgetting earlier frames as far as the patch can be rebuilt."""
        if self._factory is not None and self._used:
            cleanup_texture_cache()
            self.patch = self._build()
            self._used = False
        self._clock = OfflineClock(0.0, fps)
        self._last_t = None
        self.runner.restart(self._clock)

    def _start_audio(self) -> None:
        audio = self.patch.audio_output
        self.runner.source = audio
        if audio is None or audio is self._started_audio:
            return
        if audio.is_live:
            raise CliError("An offline render cannot use a live device.", _NO_CARD_HINT, ExitCode.DEVICE)
        audio.start()  # rewinds, so once and before the first advance
        self._started_audio = audio

    def _step(self, t: float, dt: float | None = None) -> StepResult:
        """Draw the next frame of the run, at *t*. Every frame goes through here."""
        self._start_audio()
        self._used = True
        self._last_t = t
        self._clock.seek(t, dt)
        self.runner.size = (self.width, self.height)
        return self.runner.step()

    def _pixels(self, texture: moderngl.Texture) -> np.ndarray:
        return read_pixels(texture)[::-1].copy()  # flip Y: OpenGL origin is bottom-left

    def step(self, t: float) -> StepResult:
        """Render the next frame, at *t*, and leave it on the GPU.

        There is no warm-up and the patch keeps its state. ``dt`` is the time since the frame before,
        and 0 when *t* jumps backwards.
        """
        return self._step(t, None if self._last_t is None else max(0.0, t - self._last_t))

    def render_frame(self, t: float) -> np.ndarray:
        """Render the next frame (see :meth:`step`) and return an RGBA float32 array shaped ``(H, W, 4)``.

        Pixel values are in ``[0, 1]``.  The array is already Y-flipped so the
        top row of the image is index 0 (Pillow / standard convention).
        """
        return self._pixels(self.step(t).texture)

    def iter_frames(self, times: Iterable[float], fps: float = SINGLE_FRAME_FPS) -> Iterator[np.ndarray]:
        """Render the frames of a sequence at *times*, one per step, as :meth:`render_frame` returns them.

        *fps* sets each frame's ``dt``; *times* should be spaced to match.
        """
        self._new_run(fps)
        for t in times:
            yield self._pixels(self._step(t).texture)

    def render_single(
        self, t: float, fps: float = SINGLE_FRAME_FPS, progress: Callable[[int, int], None] | None = None
    ) -> np.ndarray:
        """Render the frame at *t*, after the warm-up at *fps* that leads to it.

        *progress* is called between frames with the number done and the number in all. What it raises
        ends the render.
        """
        self._new_run(fps)
        span = max(0.0, min(t, self.warmup))
        count = math.floor(span * fps + 1e-9) + 1
        for done, earlier in enumerate(frame_times(t - (count - 1) / fps, count - 1, fps)):
            if progress is not None:
                progress(done, count)
            self._step(earlier)
        return self._pixels(self._step(t).texture)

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
        sound: bool = True,
        run_up: float = 0.0,
    ) -> None:
        """Render a video between *start_t* and *end_t* at *fps* frames per second.

        The file is written as ``<output_path>.partial`` and renamed to *output_path* only when it is
        complete. On any failure, including one raised by the patch or a ``KeyboardInterrupt``, the
        partial file is deleted and a file already at *output_path* is left alone.

        Parameters
        ----------
        start_t:
            Start time in seconds.
        end_t:
            End time in seconds (exclusive).
        fps:
            Frames per second.
        output_path:
            Destination: ``.mp4`` or ``.mov`` (H.264 video, with AAC sound from the patch's
            ``audio_output`` when there is one; needs ``ffmpeg`` on PATH), or ``.gif`` (silent,
            no ffmpeg).
        sound:
            Include the soundtrack. It is the patch's ``audio_output`` from *start_t* for the
            length of the video, padded with zeros past the end of the audio. Without an
            ``audio_output`` the video has no audio track. Ignored for GIF.
        run_up:
            Seconds rendered before *start_t* so trails and analysis settle. These frames are not
            written, and the run-up never reaches before time zero.

        Raises
        ------
        CliError
            ``USAGE`` for an unsupported extension, a size below 2 pixels or a negative run-up;
            ``MISSING_DEPENDENCY`` when ffmpeg is not on PATH; ``IO`` when ffmpeg fails.
        """
        ext = Path(output_path).suffix.lower()
        if ext not in (".mp4", ".mov", ".gif"):
            raise CliError(
                f"Video output must end in .mp4, .mov or .gif, not '{output_path}'.",
                "Choose one of those extensions.",
                ExitCode.USAGE,
            )
        if run_up < 0:
            raise CliError(f"run_up must be >= 0, got {run_up}.", "Use 0 for no run-up.", ExitCode.USAGE)
        is_gif = ext == ".gif"
        out_w, out_h = self._video_size(round_even=not is_gif)
        if not is_gif:
            _require_ffmpeg()

        count = frame_count(end_t - start_t, fps)
        lead = round(max(0.0, min(run_up, start_t)) * fps)  # frames rendered but not written
        times = frame_times(start_t - lead / fps, lead + count, fps)
        partial = f"{output_path}.partial"
        # A factory rebuilds the patch at the even size; a patch instance is cropped in the encoder.
        resize = self._factory is not None and (out_w, out_h) != (self.width, self.height)
        original = (self.width, self.height)
        try:
            if resize:
                self._resize(out_w, out_h)
            if is_gif:
                self._write_gif(times, lead, fps, partial)
            else:
                self._write_ffmpeg(times, lead, count, fps, start_t, sound, partial, out_w, out_h, ext)
            os.replace(partial, output_path)
        except BaseException:
            _remove(partial)
            raise
        finally:
            if resize:
                self._resize(*original)

        info(f"[headless] Video written → {output_path} ({count} frames @ {fps} fps)")

    def _video_size(self, round_even: bool) -> tuple[int, int]:
        """The size a video is encoded at: even for mp4/mov, rounded down with a warning."""
        out_w, out_h = (self.width & ~1, self.height & ~1) if round_even else (self.width, self.height)
        if min(out_w, out_h) < 2:
            raise CliError(
                f"A video needs at least 2x2 pixels, got {self.width}x{self.height}.",
                "Raise --width and --height.",
                ExitCode.USAGE,
            )
        if (out_w, out_h) != (self.width, self.height):
            warning(f"[headless] {self.width}x{self.height} is not even; rendering {out_w}x{out_h}.")
        return out_w, out_h

    def _resize(self, width: int, height: int) -> None:
        """Change the render size and rebuild the patch at it. Only a factory can do this."""
        previous = (self.width, self.height)
        cleanup_texture_cache()
        self.width, self.height = width, height
        try:
            self.patch = self._build()
        except BaseException:
            self.width, self.height = previous
            raise
        self._used = False

    def _soundtrack(self, start_t: float, count: int, fps: int) -> tuple[np.ndarray, int] | None:
        """The patch's audio for the video's length, and its sample rate. ``None`` without audio."""
        audio = self.patch.audio_output
        if audio is None:
            return None
        if audio.is_live:
            raise CliError("An offline render cannot use a live device.", _NO_CARD_HINT, ExitCode.DEVICE)
        timeline = audio.timeline
        first = sample_index(start_t, timeline.samplerate)
        stop = sample_index(start_t + count / fps, timeline.samplerate)
        return timeline.slice(first, stop), timeline.samplerate  # wherever the head is

    def _write_ffmpeg(
        self,
        times: list[float],
        lead: int,
        count: int,
        fps: int,
        start_t: float,
        sound: bool,
        partial: str,
        out_w: int,
        out_h: int,
        ext: str,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="oblique-export-") as scratch:
            log_path = os.path.join(scratch, "ffmpeg.log")
            cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{out_w}x{out_h}",
                "-r",
                str(fps),
                "-i",
                "pipe:0",
            ]
            track = self._soundtrack(start_t, count, fps) if sound else None
            if track is not None:
                samples, samplerate = track
                wav_path = os.path.join(scratch, "sound.wav")
                sf.write(wav_path, samples, samplerate, subtype="FLOAT")
                cmd += ["-i", wav_path, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
            cmd += [
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "16",
                "-movflags",
                "+faststart",
                "-f",
                ext.removeprefix("."),
                partial,
            ]
            # stderr goes to a file, never a pipe, so a full buffer cannot stall the encoder.
            with open(log_path, "wb") as log:
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
            assert proc.stdin is not None
            try:
                try:
                    for index, arr in enumerate(self.iter_frames(times, fps)):
                        if index < lead:
                            continue
                        rgb = (np.clip(arr[:out_h, :out_w, :3], 0.0, 1.0) * 255).astype(np.uint8)
                        proc.stdin.write(rgb.tobytes())
                    proc.stdin.close()
                except BrokenPipeError:
                    proc.wait()  # ffmpeg died: its error is the story, not the pipe
                    raise _encoder_error(log_path, proc.returncode) from None
                code = proc.wait()
                if code != 0:
                    raise _encoder_error(log_path, code)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def _write_gif(self, times: list[float], lead: int, fps: int, partial: str) -> None:
        frames = [_to_image(arr).convert("RGB") for arr in self.iter_frames(times, fps)][lead:]
        duration_ms = max(1, 1000 // fps)
        frames[0].save(
            partial,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            loop=0,
            duration=duration_ms,
        )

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
        return self.measure(self.render_single(t), t)

    def measure(self, frame: np.ndarray, t: float) -> dict:
        """The statistics of :meth:`inspect` for *frame*, already rendered at *t*."""
        return {
            "width": self.width,
            "height": self.height,
            **analyze_frame(frame),
            **self._audio_stats(t),
        }

    def inspect_sequence(self, times: list[float], fps: float = SINGLE_FRAME_FPS) -> dict:
        """Render a sequence and return frame + temporal analysis metrics.

        The frame and audio metrics are those of the last frame.
        """
        if not times:
            raise ValueError("inspect_sequence requires at least one time sample.")

        frames = list(self.iter_frames(times, fps))
        return {**self.measure(frames[-1], times[-1]), **analyze_temporal(frames)}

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
        """Release GPU resources. A context that was handed in stays, with its compiled shaders."""
        self.runner.release()
        cleanup_texture_cache()
        if self._owns_context:
            cleanup_shader_cache()
            self.ctx.release()

    def __enter__(self) -> "HeadlessRenderer":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise CliError(
            "ffmpeg is not on PATH, so the video cannot be encoded.",
            "Install it: brew install ffmpeg (macOS) or apt-get install ffmpeg (Linux). "
            "Or render PNG frames with --output-dir.",
            ExitCode.MISSING_DEPENDENCY,
            "FFMPEG_MISSING",
        )


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _encoder_error(log_path: str, code: int | None) -> CliError:
    with open(log_path, encoding="utf-8", errors="replace") as log:
        tail = log.read().splitlines()[-10:]
    detail = "\n".join(tail) or "(ffmpeg printed nothing)"
    return CliError(
        f"ffmpeg failed with exit code {code}. Its last lines:\n{detail}",
        "The video was not written.",
        ExitCode.IO,
        "EXPORT_FAILED",
    )


def _to_image(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0.0, 1.0) * 255).astype(np.uint8))
