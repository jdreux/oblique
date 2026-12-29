"""``oblique check``: whether a patch is sound, and exactly what is wrong when it is not.

Three stages run in order, and the first one that finds an error ends the check: load the patch,
draw it twice at the start with the uniform checks on, then render a stretch of it and judge the frames.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from oblique.core.errors import ExitCode, ObliqueError, collect_warnings
from oblique.core.presets import PresetLoad, unknown_keys_warning
from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result
from oblique.toolkit.session import open_renderer, session

if TYPE_CHECKING:
    import numpy as np

    from oblique.core.headless_renderer import HeadlessRenderer

SILENCE = "test:silence"
SATURATED_PIXELS = 0.4  # share of clipped pixels that makes a frame saturated
FLASH_SWING = 0.2  # change of mean luminance that counts as a swing
FLASHES_PER_SECOND = 3  # more swings than this in one second is too many
MEMORY_LIMIT = 512 * 1024 * 1024
SLOW_MS = 16.7
FULL_SIZE = (1920, 1080)
TIMED_FRAMES = 90  # frames timed at full size on a GPU
SOFTWARE_FRAMES = 3  # enough to fill the target pool, where timing means nothing
# Failures of the caller or the machine, not findings about the patch.
_NOT_THE_PATCH = {
    "USAGE_ERROR",
    "GL_CONTEXT_UNAVAILABLE",
    "INTERNAL",
    "FFMPEG_MISSING",
    "PARAM_UNKNOWN",
    "PARAM_OUT_OF_RANGE",
    "PARAM_FILE_INVALID",
    "PRESET_NOT_FOUND",
    "PRESET_INVALID",
    "SCENE_NOT_FOUND",
}
_SOFTWARE = ("llvmpipe", "softpipe", "swrast", "software")


@dataclass
class Finding:
    code: str
    severity: Literal["error", "warn"]
    message: str
    hint: str = ""
    file: str | None = None
    line: int | None = None


@dataclass
class CheckStats:
    """What was measured. A value is ``None`` when the check stopped before measuring it."""

    audio: str  # the audio source used; "none" for a patch without sound
    modules: list[str] = field(default_factory=list)  # classes of the modules drawn at the start
    passes: int | None = None  # shader passes in one frame at the start
    frame_ms: float | None = None  # median time of a frame at the check's size, with its readback
    frame_ms_1080p_p95: float | None = None  # None on a software renderer
    texture_bytes: int | None = None  # texture memory held at 1920x1080


@dataclass
class CheckReport(Result):
    status: Literal["pass", "warn", "fail"]
    findings: list[Finding]
    stats: CheckStats

    @property
    def exit_code(self) -> int:
        return ExitCode.CHECK_FAILED if self.status == "fail" else ExitCode.OK

    def summary(self) -> str:
        lines = [f"check: {self.status}"]
        for item in self.findings:
            lines.append(f"{item.severity}[{item.code}]: {item.message}")
            if item.file:
                lines.append(f"  at {item.file}" + (f":{item.line}" if item.line else ""))
            if item.hint:
                lines.append(f"  hint: {item.hint}")
        s = self.stats
        if s.passes is not None:
            lines.append(f"{s.passes} passes ({', '.join(s.modules)}), audio {s.audio}")
        return "\n".join(lines)


@tool("check_patch", "Say whether a patch is sound, and what is wrong when it is not.", cli="check")
def check_patch(
    *,
    patch: str,
    audio: str = "test:groove",
    set: dict[str, float] | None = None,
    params: str | None = None,
    preset: str | None = None,
    scene: str | None = None,
    duration: float = 4.0,
    fps: int = 30,
    width: int = 480,
    height: int = 270,
    strict: bool = False,
) -> CheckReport:
    """Load the patch, compile its shaders and render it, then list what is wrong.

    The command exits with 1 when the status is fail.

    Args:
        duration: Seconds rendered and judged, from time 0.
        strict: Count warnings as failures.
    """
    if not duration > 0 or fps <= 0:
        raise ObliqueError("USAGE_ERROR", f"duration and fps must be > 0, got {duration} and {fps}.")
    findings: list[Finding] = []
    stats = CheckStats(audio=audio)
    options = {
        "patch": patch,
        "width": width,
        "height": height,
        "audio": audio,
        "set": set,
        "params": params,
        "preset": preset,
        "scene": scene,
    }
    with collect_warnings(isolated=True), session():
        try:
            _check(options, duration, fps, findings, stats)
        except ObliqueError as err:
            if err.code in _NOT_THE_PATCH:
                raise
            findings.append(Finding(err.code, "error", err.message, err.hint, err.file, err.line))
    failing = {"error", "warn"} if strict else {"error"}
    status = "fail" if any(f.severity in failing for f in findings) else "warn" if findings else "pass"
    return CheckReport(status, findings, stats)


def _check(options: dict, duration: float, fps: int, findings: list[Finding], stats: CheckStats) -> None:
    from oblique.core.frame import frame_count, frame_times

    times = frame_times(0.0, frame_count(duration, fps), fps)
    with open_renderer(**options) as renderer:  # stage 1: load
        has_audio = renderer.patch.audio_output is not None
        if not has_audio:
            stats.audio = "none"
        if renderer.preset_unknown:
            unknown = unknown_keys_warning(PresetLoad(options["preset"], renderer.preset_unknown))
            findings.append(Finding(unknown.code, "warn", unknown.message, unknown.hint))
        findings += _graph(renderer, fps, stats)  # stage 2
        if any(f.severity == "error" for f in findings):
            return
        frames = _render(renderer, times, fps, stats)  # stage 3
    findings += frames.findings(fps)

    if has_audio and options["audio"] != SILENCE and not frames.blank and not frames.nan:
        if _same_in_silence(options, times, fps, frames.images):
            findings.append(
                Finding(
                    "NOT_AUDIO_REACTIVE",
                    "warn",
                    "The patch opens audio, but silence gives the same picture.",
                    "Drive a parameter from AudioFeatures or FFTBands.",
                )
            )
    findings += _at_full_size(options, fps, stats)


def _graph(renderer: HeadlessRenderer, fps: int, stats: CheckStats) -> list[Finding]:
    """Draw the first two frames with the uniform checks on."""
    from oblique.core import renderer as gl
    from oblique.modules.core.base_av_module import record_feeds

    was_on = gl.debug_mode()
    gl.set_debug_mode(True)
    try:
        with collect_warnings(isolated=True) as warnings, gl.record_draws() as draws, record_feeds() as feeds:
            renderer.step(0.0)
            first = len(draws)
            renderer.step(1.0 / fps)  # history buffers exist only from the second frame
    finally:
        gl.set_debug_mode(was_on)
    stats.passes = first
    stats.modules = list(dict.fromkeys(name for name, _, _ in draws))
    return _uniform_findings(warnings, draws) + _colour_findings(feeds)


def _colour_findings(feeds: list) -> list[Finding]:
    """Whether the picture is finished once: see docs/colour.md."""
    from oblique.core.registry import output_of

    inputs: dict[int, list] = {}
    for parent, module in feeds:
        if parent is not None:
            inputs.setdefault(id(parent), []).append(module)

    def light(module) -> str | None:
        """What *module* draws; for one that passes light through, what its inputs draw."""
        if not module.passes_light:
            return output_of(type(module))
        seen = {light(source) for source in inputs.get(id(module), [])}
        return "display" if "display" in seen else "linear" if "linear" in seen else None

    findings: dict[str, Finding] = {}
    roots = [module for parent, module in feeds if parent is None]
    if roots and light(roots[-1]) == "linear":
        name = type(roots[-1]).__name__
        findings[name] = Finding(
            "NOT_FINISHED",
            "warn",
            f"{name} is the last module and draws linear light, which looks dark and clips on screen.",
            "Return module.finish(), or end the chain with GradeModule.",
        )
    for parent, module in feeds:
        if parent is None or not parent.expects_linear or light(module) != "display":
            continue
        source, target = type(module).__name__, type(parent).__name__
        findings[f"{source}>{target}"] = Finding(
            "DOUBLE_FINISH",
            "warn",
            f"{source} draws a finished picture and feeds {target}, which expects linear light.",
            "Finish once, at the end of the chain.",
        )
    return list(findings.values())


def _uniform_findings(warnings: Sequence[ObliqueError], draws: list) -> list[Finding]:
    """One finding per module and shader.

    A uniform is missing only if no pass of that shader was given it: passes that share a shader,
    such as the levels of a blur, may each use a part of its inputs.
    """
    given: dict[str, set[str]] = {}
    for _, shader, names in draws:
        given.setdefault(shader, set()).update(names)
    merged: dict[tuple[str, str, str | None], set[str]] = {}
    for warning in warnings:
        if warning.code not in ("UNIFORM_MISSING", "UNIFORM_EXTRA"):
            continue
        names = set(warning.details["uniforms"])
        if warning.code == "UNIFORM_MISSING":
            names -= given.get(warning.file, set())
        if names:
            merged.setdefault((warning.code, warning.file, warning.details["module"]), set()).update(names)
    findings = []
    for (code, shader, module), names in merged.items():
        missing = code == "UNIFORM_MISSING"
        what = "expects uniforms that Python does not provide" if missing else "ignores uniforms that Python provides"
        findings.append(
            Finding(
                code,
                "error" if missing else "warn",
                f"{module}: the shader {what}: {', '.join(sorted(names))}",
                "Make the uniform names returned by prepare_uniforms match the shader's.",
                shader,
            )
        )
    return findings


@dataclass
class _Frames:
    """What the rendered frames showed, gathered one frame at a time."""

    images: list = field(default_factory=list)  # (H, W, 3) uint8
    blank: bool = True
    nan: int = 0  # frames holding NaN or infinity
    first_nan: int | None = None
    saturated: int = 0
    motion: list[float] = field(default_factory=list)
    luminance: list[float] = field(default_factory=list)

    def add(self, pixels: np.ndarray, previous: np.ndarray | None) -> np.ndarray:
        """Take in one frame and return it with NaN and infinity zeroed, for the next call."""
        import numpy as np

        from oblique.core.frame_analysis import analyze_frame, analyze_temporal

        if not np.isfinite(pixels).all():
            self.nan += 1
            if self.first_nan is None:
                self.first_nan = len(self.images)
            pixels = np.nan_to_num(pixels, nan=0.0, posinf=1.0, neginf=0.0)
        metrics = analyze_frame(pixels)
        self.blank = self.blank and metrics["is_blank"]
        self.saturated += metrics["clipped_ratio"] > SATURATED_PIXELS
        self.luminance.append(metrics["mean_brightness"])
        if previous is not None:
            self.motion += analyze_temporal([previous, pixels])["motion_profile"]
        self.images.append((np.clip(pixels[:, :, :3], 0.0, 1.0) * 255).astype(np.uint8))
        return pixels

    def findings(self, fps: int) -> list[Finding]:
        from oblique.core.frame_analysis import STATIC_MOTION

        found = []
        count = len(self.images)
        if self.nan:
            message = f"{self.nan} of {count} frames hold NaN or infinity, first at {self.first_nan / fps:.2f} s."
            hint = "Guard divisions, sqrt, log and pow in the shaders."
            found.append(Finding("FRAME_NAN", "error", message, hint))
        elif self.blank:
            message = f"All {count} frames are black."
            hint = "Look at one with oblique render; check levels, alpha and the module that is returned."
            found.append(Finding("FRAME_BLANK", "error", message, hint))
        if self.saturated > count / 2:
            message = f"Over {SATURATED_PIXELS:.0%} of the pixels are clipped in {self.saturated} of {count} frames."
            found.append(Finding("FRAME_SATURATED", "warn", message, "Lower the exposure, gain or blend amount."))
        still = self.motion and sum(self.motion) / len(self.motion) < STATIC_MOTION
        if still and not self.blank and not self.nan:
            hint = "Animate something with t or with the audio."
            found.append(Finding("STATIC", "warn", "The picture barely changes.", hint))
        swings = most_swings(self.luminance, fps)
        if swings > FLASHES_PER_SECOND:
            message = f"Mean brightness swings by over {FLASH_SWING} {swings} times within one second."
            hint = "Smooth the flashes or make them smaller: they can trigger seizures."
            found.append(Finding("FLASH_RATE", "warn", message, hint))
        return found


def most_swings(values: Sequence[float], window: int) -> int:
    """The most rises and falls of more than ``FLASH_SWING`` within any *window* values."""
    swings: list[int] = []
    low = high = values[0]
    rising: bool | None = None
    for index, value in enumerate(values):
        low, high = min(low, value), max(high, value)
        if rising is not True and value - low > FLASH_SWING:
            rising, high = True, value
            swings.append(index)
        elif rising is not False and high - value > FLASH_SWING:
            rising, low = False, value
            swings.append(index)
    return max((sum(start <= other < start + window for other in swings) for start in swings), default=0)


def _render(renderer: HeadlessRenderer, times: list[float], fps: int, stats: CheckStats) -> _Frames:
    frames = _Frames()
    sequence = renderer.iter_frames(times, fps)
    previous = None
    durations = []
    for _ in times:
        started = time.perf_counter()
        pixels = next(sequence)
        durations.append((time.perf_counter() - started) * 1000.0)
        previous = frames.add(pixels, previous)
    stats.frame_ms = round(sorted(durations)[len(durations) // 2], 3)
    return frames


def _same_in_silence(options: dict, times: list[float], fps: int, images: list) -> bool:
    """Whether every frame matches within the golden tolerance when the audio is silent."""
    import numpy as np

    from oblique.testing.golden import diff

    with open_renderer(**{**options, "audio": SILENCE}) as renderer:
        for pixels, image in zip(renderer.iter_frames(times, fps), images):
            silent = (np.clip(np.nan_to_num(pixels[:, :, :3]), 0.0, 1.0) * 255).astype(np.uint8)
            if not diff(image, silent).matches:
                return False
    return True


def _is_software(gl_renderer: str) -> bool:
    return any(name in gl_renderer.lower() for name in _SOFTWARE)


def _at_full_size(options: dict, fps: int, stats: CheckStats) -> list[Finding]:
    """Texture memory and, on a GPU, frame time at 1920x1080."""
    from oblique.core.renderer import target_pool

    width, height = FULL_SIZE
    durations = []
    with open_renderer(**{**options, "width": width, "height": height}) as renderer:
        software = _is_software(renderer.ctx.info["GL_RENDERER"])
        for index in range(SOFTWARE_FRAMES if software else TIMED_FRAMES):
            started = time.perf_counter()
            renderer.step(index / fps)
            renderer.ctx.finish()
            durations.append((time.perf_counter() - started) * 1000.0)
        stats.texture_bytes = target_pool().stats.bytes

    findings = []
    if stats.texture_bytes > MEMORY_LIMIT:
        message = f"About {stats.texture_bytes // 2**20} MB of textures at {width}x{height}, over 512 MB."
        hint = "Use fewer passes, or give passes a smaller width and height."
        findings.append(Finding("TEXTURE_MEMORY", "warn", message, hint))
    if not software:
        ordered = sorted(durations)
        p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
        stats.frame_ms_1080p_p95 = round(p95, 3)
        if p95 > SLOW_MS:
            message = f"95th-percentile frame time at {width}x{height} is {p95:.1f} ms, over {SLOW_MS}."
            findings.append(Finding("SLOW", "warn", message, "Cut shader loop counts, passes or pass sizes."))
    return findings
