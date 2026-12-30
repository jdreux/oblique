"""The tools that render a frame or a sequence, and the ``oblique render`` command over both."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import command, tool
from oblique.toolkit.results import ImagePath, Result, to_json
from oblique.toolkit.session import open_renderer, output_file, output_folder, save_image

_VIDEO_FORMATS = (".mp4", ".mov", ".gif")


class _Measured(Result):
    """A result with metrics. ``inspecting`` makes the text form the metrics alone, as JSON."""

    path: str | None
    metrics: dict[str, Any] | None
    inspecting = False

    def summary(self) -> str:
        if self.inspecting or self.path is None:
            return json.dumps(to_json(self.metrics), indent=2)
        return f"Wrote {self.path}\n{self.describe()}"

    def describe(self) -> str:
        raise NotImplementedError


@dataclass
class FrameResult(_Measured):
    path: ImagePath | None  # None when the frame was only measured
    t: float
    metrics: dict[str, Any]

    def describe(self) -> str:
        m = self.metrics
        text = f"t={self.t:g} s, {m['width']}x{m['height']}, brightness {m['mean_brightness']:.3f}"
        return text + (", blank" if m["is_blank"] else "")


@dataclass
class VideoResult(_Measured):
    path: str | None  # the video, or the folder of a PNG sequence; None when it was only measured
    duration: float
    fps: int
    has_audio: bool
    frames: int
    metrics: dict[str, Any] | None = None  # of the last frame and the motion between frames

    def describe(self) -> str:
        sound = "with sound" if self.has_audio else "silent"
        return f"{self.frames} frames, {self.duration:.2f} s at {self.fps} fps, {sound}"


@tool("render_frame", "Render one frame of a patch to an image and measure it.", cli="render")
def render_frame(
    *,
    patch: str,
    t: float = 0.0,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
    warmup: float = 2.0,
    out_dir: str | None = None,
    output: str | None = None,
    save: bool = True,
) -> FrameResult:
    """Render the frame at one moment. The audio is heard up to that moment.

    Args:
        t: Time of the frame in seconds.
        fps: Frame rate of the run-up to the frame.
        warmup: Seconds rendered before the frame, so trails and analysis are settled. 0 turns it off.
        output: Exact path of the image, instead of frame.png in out_dir.
        save: Write the image. Without it only the metrics are returned.
    """
    _check_fps(fps)
    options = {
        "width": width,
        "height": height,
        "audio": audio,
        "seed": seed,
        "set": set,
        "params": params,
        "preset": preset,
        "scene": scene,
    }
    with open_renderer(patch, warmup=warmup, **options) as renderer:
        pixels = renderer.render_single(t, fps)
        path = save_image(pixels, output_file("render_frame", out_dir, "frame.png", output)) if save else None
        return FrameResult(path, t, renderer.measure(pixels, t))


def _frames_held(given: dict[str, Any]) -> float:
    """Measuring keeps every frame, and so does a GIF, as 3 bytes a pixel instead of 16."""
    frames = given["duration"] * given["fps"]
    if given["metrics"] or not given["save"]:
        return frames
    is_gif = Path(given["output"]).suffix.lower() == ".gif" if given["output"] else given["format"] == "gif"
    return frames * 3 / 16 if is_gif else 0


@tool(
    "render_video",
    "Render a stretch of a patch to a video with its sound, or to PNG frames.",
    cli="render",
    holds=_frames_held,
)
def render_video(
    *,
    patch: str,
    start: float = 0.0,
    duration: float = 5.0,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
    sound: bool = True,
    format: Literal["mp4", "mov", "gif", "png"] = "mp4",
    out_dir: str | None = None,
    output: str | None = None,
    metrics: bool = False,
    save: bool = True,
) -> VideoResult:
    """Render consecutive frames. There is no run-up: trails build from the first frame.

    Args:
        start: Time of the first frame in seconds.
        duration: Length in seconds. At least one frame is rendered.
        sound: Give an mp4 or mov the patch's audio.
        format: File format when output is not given. png writes frame_0000.png and so on into out_dir.
        output: Exact path of the video, ending in .mp4, .mov or .gif.
        metrics: Also measure the last frame and the motion between frames, in a second pass.
        save: Write the file. Without it only the metrics are returned.
    """
    from oblique.core.frame import frame_count, frame_times

    _check_fps(fps)
    if not duration >= 0:
        raise ObliqueError("USAGE_ERROR", f"duration must be >= 0, got {duration}.")
    count = frame_count(duration, fps)
    times = frame_times(start, count, fps)
    path: Path | None = None
    has_audio = False
    measured = None
    options = {
        "width": width,
        "height": height,
        "audio": audio,
        "seed": seed,
        "set": set,
        "params": params,
        "preset": preset,
        "scene": scene,
    }
    with open_renderer(patch, **options) as renderer:
        if save and output is None and format == "png":
            path = output_folder("render_video", out_dir)
            renderer.render_sequence(times, str(path), fps)
        elif save:
            path = output_file("render_video", out_dir, f"video.{format}", output)
            renderer.render_video(start, start + count / fps, fps, str(path), sound=sound)
            has_audio = sound and path.suffix.lower() != ".gif" and renderer.patch.audio_output is not None
        if metrics or not save:
            measured = renderer.inspect_sequence(times, fps)
    return VideoResult(None if path is None else str(path), count / fps, fps, has_audio, count, measured)


def _check_fps(fps: int) -> None:
    if fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"fps must be > 0, got {fps}.")


@command("render", "Render a patch headlessly to image(s) or video.")
def render(
    *,
    patch: str,
    t: float | None = None,
    start: float | None = None,
    duration: float | None = None,
    frames: int | None = None,
    width: int = 480,
    height: int = 270,
    fps: int = 30,
    audio: str = "patch",
    seed: int = 0,
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
    warmup: float = 2.0,
    output: str | None = None,
    output_dir: str | None = None,
    out_dir: str | None = None,
    no_audio: bool = False,
    inspect: bool = False,
) -> FrameResult | VideoResult:
    """Render a patch off screen. The audio moves with the picture: each frame hears the audio up to its own time.

    Without --output or --output-dir the file goes into a new folder under .oblique/out/, and with
    --inspect alone nothing is written.

    Args:
        t: Time in seconds of a single frame. 0 when not given.
        start: Time of the first frame of a sequence or video. Needs --duration or --frames.
        duration: Length in seconds of a sequence or video.
        frames: Number of frames of a sequence or video, instead of --duration.
        warmup: Seconds rendered before a single frame, so trails and analysis are settled. 0 turns it
            off. Sequences and video have no run-up.
        output: Output path: an image such as .png for a single frame, .mp4/.mov (with sound) or .gif for video.
        output_dir: Folder for a PNG sequence (frame_0000.png and so on).
        no_audio: Video without a soundtrack. GIF is always silent.
        inspect: Print JSON frame stats, with motion stats for several frames, and audio_rms and
            audio_peak for the 50 ms before the frame.
    """
    sequence = duration is not None or frames is not None
    problem = None
    if fps <= 0:
        problem = "--fps must be > 0"
    elif frames is not None and frames <= 0:
        problem = "--frames must be > 0"
    elif duration is not None and frames is not None:
        problem = "use either --duration or --frames, not both"
    elif start is not None and t is not None:
        problem = "use either --t (a single frame) or --start (a sequence), not both"
    elif start is not None and not sequence:
        problem = "--start needs --duration or --frames; use --t for a single frame"
    if problem:
        raise ObliqueError("USAGE_ERROR", problem, "See 'oblique render --help'.")

    first = start if start is not None else t or 0.0
    shared = {
        "patch": patch,
        "width": width,
        "height": height,
        "fps": fps,
        "audio": audio,
        "seed": seed,
        "set": set,
        "params": params,
        "preset": preset,
        "scene": scene,
        "out_dir": out_dir,
    }
    save = not inspect or output is not None or output_dir is not None
    result: FrameResult | VideoResult
    if output is not None:
        single = not sequence or Path(output).suffix.lower() not in _VIDEO_FORMATS
    else:
        single = not sequence and output_dir is None
    if single:
        result = render_frame(t=first, warmup=warmup, output=output, save=save, **shared)
    else:
        to_folder = output is None and output_dir is not None
        result = render_video(
            start=first,
            duration=duration if duration is not None else (frames or 1) / fps,
            sound=not no_audio,
            format="png" if to_folder else "mp4",
            output=output,
            metrics=inspect,
            save=save,
            **{**shared, "out_dir": output_dir if to_folder else out_dir},
        )
    result.inspecting = inspect
    return result
