"""Core runtime for Oblique.

This module hosts :class:`ObliqueEngine`, the high level coordinator that ties
audio inputs, processing operators and shader based AV modules together.  The
engine drives the classic Oblique flow of **Input → Processing → AV Module →
Output**, rendering the final composition to screen.

The current implementation targets Apple Silicon and assumes an OpenGL 3.3 /
GLSL 330 context provided by macOS' Metal backed driver.  Other platforms have
not been tested.
"""

import ctypes
import os
import subprocess
import sys
from collections.abc import Callable
from typing import Dict, Literal, Optional

import glfw  # type: ignore
import moderngl

from oblique.core.av_config import stored_offset_ms
from oblique.core.errors import ObliqueError
from oblique.core.logger import debug, error, info, warning
from oblique.core.monitors import pick_monitor
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.pacing import FrameLimiter
from oblique.core.performance_monitor import PerformanceMonitor
from oblique.core.playback import output_device_name, play
from oblique.core.renderer import render_fullscreen_quad
from oblique.core.runner import FrameRunner, LiveClock, StepResult
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
from oblique.inputs.audio.sources import AudioDeviceError

PixelDensity = int | Literal["auto"]


def render_size(window: "glfw._GLFWwindow", pixel_density: PixelDensity, render_scale: float) -> tuple[int, int]:
    """The width and height to draw at for *window*, in pixels.

    This is the window's logical size times *pixel_density*, times *render_scale*. The density
    ``auto`` is that of the framebuffer, which is 2 on a Retina screen.
    """
    if pixel_density == "auto":
        width, height = glfw.get_framebuffer_size(window)
    else:
        width, height = (side * pixel_density for side in glfw.get_window_size(window))
    return max(1, round(width * render_scale)), max(1, round(height * render_scale))


def startup_render_size(
    width: int,
    height: int,
    monitor: int | str | None,
    pixel_density: PixelDensity,
    render_scale: float,
    fullscreen: bool = False,
) -> tuple[int, int]:
    """:func:`render_size` of the window the engine is going to open, for building its patch.

    A hidden window of the same size on the same monitor is asked, then closed. In fullscreen the
    size is that of the monitor's video mode, and the hidden window only tells its pixel density.
    """
    window = _open_window(width, height, "Oblique", monitor, visible=False)
    try:
        if not fullscreen:
            return render_size(window, pixel_density, render_scale)
        mode = glfw.get_video_mode(_find_monitor(monitor))
        if pixel_density == "auto":
            density = glfw.get_framebuffer_size(window)[0] / max(1, glfw.get_window_size(window)[0])
        else:
            density = pixel_density
        width, height = (max(1, round(side * density * render_scale)) for side in mode.size)
        return width, height
    finally:
        glfw.destroy_window(window)


def check_monitor(wanted: int | str | None) -> None:
    """Raise :class:`ObliqueError` unless a connected monitor matches *wanted*."""
    if not glfw.init():
        raise RuntimeError("Failed to initialize GLFW")
    _find_monitor(wanted)


def _monitor_name(monitor: "glfw._GLFWmonitor") -> str:
    name = glfw.get_monitor_name(monitor) or "Unknown"
    return name.decode(errors="replace") if isinstance(name, bytes) else name


def _find_monitor(wanted: int | str | None) -> "Optional[glfw._GLFWmonitor]":
    """The monitor :func:`~oblique.core.monitors.pick_monitor` names; the primary one for None."""
    if wanted is None:
        return glfw.get_primary_monitor()
    monitors = glfw.get_monitors()
    return monitors[pick_monitor([_monitor_name(monitor) for monitor in monitors], wanted)]


def _monitor_id(monitor: object) -> object:
    """What two handles of one monitor share: the address behind a GLFW pointer."""
    return ctypes.addressof(monitor.contents) if isinstance(monitor, ctypes._Pointer) else monitor


def _centred(monitor: "glfw._GLFWmonitor", width: int, height: int) -> tuple[int, int]:
    """Where a window of *width* by *height* sits in the middle of *monitor*."""
    left, top = glfw.get_monitor_pos(monitor)
    area = glfw.get_monitor_workarea(monitor)
    return left + (area[2] - width) // 2, top + (area[3] - height) // 2


def _keep_awake() -> "Optional[subprocess.Popen]":
    """On macOS, stop the display sleeping for as long as this process lives."""
    if sys.platform != "darwin":
        return None
    try:
        return subprocess.Popen(
            ["caffeinate", "-d", "-w", str(os.getpid())],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        warning(f"The display may sleep: caffeinate did not start ({exc})")
        return None


def _open_window(
    width: int,
    height: int,
    title: str,
    monitor: int | str | None,
    visible: bool = True,
    fullscreen: bool = False,
) -> "glfw._GLFWwindow":
    """Open a window with an OpenGL 3.3 core context, centred on *monitor* if one is given.

    With *fullscreen* it covers that monitor, or the primary one, at its current video mode, and
    *width* and *height* are not used.
    """
    if not glfw.init():
        raise RuntimeError("Failed to initialize GLFW")

    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.VISIBLE, visible)
    # A fullscreen output must stay up when another window takes the focus.
    glfw.window_hint(glfw.AUTO_ICONIFY, False)

    target = _find_monitor(monitor) if monitor is not None or fullscreen else None
    if fullscreen:
        if not target:
            raise ObliqueError("GL_CONTEXT_UNAVAILABLE", "There is no monitor to fill.", "A display is needed.")
        mode = glfw.get_video_mode(target)
        # Ask for the mode the monitor is in, so that it does not switch.
        for hint, value in zip((glfw.RED_BITS, glfw.GREEN_BITS, glfw.BLUE_BITS), mode.bits):
            glfw.window_hint(hint, value)
        glfw.window_hint(glfw.REFRESH_RATE, mode.refresh_rate)
        width, height = mode.size

    window = glfw.create_window(width, height, title, target if fullscreen else None, None)
    if not window:
        glfw.terminate()
        raise RuntimeError("Failed to create GLFW window")

    if fullscreen:
        glfw.set_input_mode(window, glfw.CURSOR, glfw.CURSOR_HIDDEN)
    elif target is not None:
        x, y = _centred(target, width, height)
        glfw.set_window_pos(window, x, y)
        debug(f"Positioned window on monitor {monitor} at ({x}, {y})")
    return window


class ObliqueEngine:
    """Coordinate input capture, processing and shader based rendering.

    The engine consumes an :class:`~oblique.core.oblique_patch.ObliquePatch` produced by a
    user-defined *patch* function.  It pulls data from ``BaseAudioInput``
    implementations, feeds it through processing operators and hands the results to
    the active AV module for fragment‑shader rendering.  The design mirrors
    Shadertoy: a stock vertex shader draws a fullscreen quad while module fragment
    shaders produce the visuals.  Audio playback is managed in a separate thread,
    and while a file plays, its position is the patch's time.

    Notes
    -----
    Currently optimised for Apple Silicon and GLSL 330; other platforms are
    untested.  See ``projects/demo/demo_audio_file.py`` for an example patch.
    """

    def __init__(
        self,
        patch: ObliquePatch,
        width: int = 800,
        height: int = 600,
        title: str = "Oblique MVP",
        target_fps: int = 60,
        monitor: int | str | None = None,
        pixel_density: PixelDensity = 1,
        render_scale: float = 1.0,
        vsync: bool = True,
        av_offset_ms: Optional[float] = None,
        fullscreen: bool = False,
    ):
        """
        Initialize the Oblique engine with a patch and display settings.

        Args:
            patch: The ObliquePatch containing modules and inputs
            width: Window width in pixels
            height: Window height in pixels
            title: Window title
            target_fps: Target frame rate for rendering
            monitor: Index or part of the name of the monitor to open on (None for the primary)
            pixel_density: Pixels drawn per logical window pixel, or ``auto``; see :func:`render_size`
            render_scale: Factor on that size
            vsync: Present frames in step with the display's refresh
            av_offset_ms: How much earlier the picture reacts to the sound. None for the value
                stored for the sound output by ``oblique calibrate``
            fullscreen: Fill that monitor, with the cursor hidden. If it is disconnected, the
                engine goes on in a window on the primary display and reports it to
                :attr:`on_status`
        """
        self.patch = patch
        self.width = width
        self.height = height
        self.title = title
        self.target_fps = target_fps
        self.vsync = vsync
        self.limiter = FrameLimiter(target_fps, vsync)
        self.av_offset_ms = av_offset_ms
        self.monitor = monitor
        self.pixel_density = pixel_density
        self.render_scale = render_scale
        self.fullscreen = fullscreen
        # Called on the render thread with each change of state, such as a lost display
        self.on_status: Optional[Callable[[dict], None]] = None
        self.audio_required = False  # True: a patch with sound needs a sound output to start
        self._fullscreen_monitor: object = None  # which one is filled
        self._lost_monitor: Optional[str] = None  # its name, once it is gone
        self._awake: Optional[subprocess.Popen] = None

        # Performance monitoring
        self.performance_monitor = PerformanceMonitor()

        # OpenGL context
        self.window: Optional[glfw._GLFWwindow] = None
        self.ctx: Optional[moderngl.Context] = None

        # What the patch opens with. From then on the runner has what is heard and played.
        self.audio_output: Optional[BaseAudioInput] = patch.audio_output

        # False stops the render loop
        self.running = False
        # Draws the frames; made with the window. It holds the patch being shown.
        self.runner: Optional[FrameRunner] = None

    def run(
        self,
        before_frame: Optional[Callable[[], None]] = None,
        after_frame: Optional[Callable[[StepResult], None]] = None,
    ) -> None:
        """
        Open the window, play the audio and show frames until the window closes or :meth:`stop`.

        An error in the patch leaves the last good picture on screen; see :class:`FrameRunner`.

        Args:
            before_frame: Called before each frame, where ``runner.patch`` may be replaced
            after_frame: Called with the result once a frame is on screen. Without it, the frame
                rate is logged every 60 frames

        A summary of the frame intervals is logged when the loop ends.
        """
        try:
            # Setup window and OpenGL context
            self._create_window()
            self.running = True
            self._awake = _keep_awake()

            info(f"Starting Oblique engine with patch {self.patch}")

            self._start_audio()

            while not glfw.window_should_close(self.window):
                if before_frame is not None:
                    before_frame()
                if not self.running:
                    break

                result = self._show_next_frame()
                if after_frame is not None:
                    after_frame(result)
                elif result.frame.index % 60 == 59:
                    stats = self.performance_monitor.get_stats()
                    pacing = result.stats
                    debug(
                        f"{result.frame.t:.1f}s, {result.frame.index + 1} frames: {stats['avg_fps']:.1f} FPS, "
                        f"{stats['frame_time_ms']:.1f} ms per frame, interval p50 {pacing.interval_p50_ms:.2f} ms "
                        f"p99 {pacing.interval_p99_ms:.2f} ms, {pacing.dropped} dropped"
                    )

        except Exception as e:
            error(f"Error in Oblique engine: {e}")
            raise
        finally:
            if self.runner is not None:
                info(self.runner.intervals.summary())
            self.cleanup()

    def _start_audio(self) -> None:
        """Start the patch's audio, if any, and load the offset between picture and sound."""
        if self.audio_required and self.audio_output is not None and output_device_name() is None:
            raise AudioDeviceError("There is no sound output, and --audio-required asks for one.")
        play(self.runner, self.audio_output)
        offset_ms = self.av_offset_ms
        if offset_ms is None:
            device = output_device_name()
            offset_ms = stored_offset_ms(device) if device else 0.0
        if offset_ms:
            info(f"Audio/video offset: {offset_ms:+g} ms")
        self.runner.av_offset = offset_ms / 1000.0

    def stop(self) -> None:
        """Leave the render loop before the next frame."""
        self.running = False

    def _create_window(self) -> None:
        """Create and configure the GLFW window."""
        self.window = _open_window(self.width, self.height, self.title, self.monitor, fullscreen=self.fullscreen)
        if self.fullscreen:
            self._fullscreen_monitor = _monitor_id(glfw.get_window_monitor(self.window))
            glfw.set_monitor_callback(self._on_monitor_event)

        glfw.make_context_current(self.window)
        glfw.swap_interval(1 if self.vsync else 0)
        self.ctx = moderngl.create_context()

        # Set the context globally
        from oblique.core.renderer import set_ctx

        set_ctx(self.ctx)

        self.runner = FrameRunner(
            self.patch,
            LiveClock(self.target_fps),
            source=self.audio_output,
            ctx=self.ctx,
            size=render_size(self.window, self.pixel_density, self.render_scale),
        )
        self._pace_for_display()

    def _pace_for_display(self) -> None:
        """Set how long a frame should stay on screen, and how the loop waits, for the window's display."""
        monitor = _find_monitor(self.monitor)
        video_mode = glfw.get_video_mode(monitor) if monitor else None
        refresh = video_mode.refresh_rate if video_mode else 0
        self.runner.intervals.period = max(1.0 / (refresh or self.target_fps), 1.0 / self.target_fps)
        self.limiter = FrameLimiter(self.target_fps, self.vsync, refresh=refresh)

    @property
    def full_size(self) -> tuple[int, int]:
        """The width and height that are drawn at a ``render_scale`` of 1, while it runs."""
        return render_size(self.window, self.pixel_density, 1.0)

    @staticmethod
    def list_monitors() -> None:
        """List all available monitors and their information."""
        if not glfw.init():
            error("Failed to initialize GLFW")
            return

        monitors = glfw.get_monitors()
        info(f"Found {len(monitors)} monitor(s):")

        for i, monitor in enumerate(monitors):
            name = glfw.get_monitor_name(monitor)
            video_mode = glfw.get_video_mode(monitor)
            if video_mode:
                info(f"  Monitor {i}: {name} ({video_mode.size[0]}x{video_mode.size[1]} @ {video_mode.refresh_rate}Hz)")
            else:
                info(f"  Monitor {i}: {name} (no video mode available)")

        glfw.terminate()

    def _show_next_frame(self) -> StepResult:
        """Draw one frame, put it on screen and handle window events."""
        if self.runner is None:
            raise RuntimeError("OpenGL context not initialized")

        self.performance_monitor.begin_frame()
        self.runner.size = render_size(self.window, self.pixel_density, self.render_scale)
        result = self.runner.step()
        self._display(result.texture)
        self.runner.presented()
        glfw.poll_events()
        if self._lost_monitor is not None:
            self._leave_fullscreen()
        self.performance_monitor.end_frame()
        return result

    def _on_monitor_event(self, monitor: "glfw._GLFWmonitor", event: int) -> None:
        """GLFW's monitor callback: note that the filled monitor is gone. The loop acts on it."""
        if event == glfw.DISCONNECTED and self.fullscreen and _monitor_id(monitor) == self._fullscreen_monitor:
            self._lost_monitor = _monitor_name(monitor)

    def _leave_fullscreen(self) -> None:
        """Go on in a window on the primary display, the filled monitor being gone."""
        name, self._lost_monitor = self._lost_monitor, None
        self.fullscreen = False
        self.monitor = None
        width, height, x, y = self.width, self.height, 0, 0
        primary = glfw.get_primary_monitor()
        if primary:
            area = glfw.get_monitor_workarea(primary)
            width, height = min(width, area[2]), min(height, area[3])
            x, y = _centred(primary, width, height)
        glfw.set_window_monitor(self.window, None, x, y, width, height, 0)
        glfw.set_input_mode(self.window, glfw.CURSOR, glfw.CURSOR_NORMAL)
        glfw.swap_interval(1 if self.vsync else 0)
        self._pace_for_display()
        warning(f"Monitor '{name}' was disconnected. Showing in a window on the primary display.")
        self._emit_status({"display": "lost", "monitor": name, "fullscreen": False})

    def _emit_status(self, status: dict) -> None:
        if self.on_status is None:
            return
        try:
            self.on_status(status)
        except Exception as exc:  # a listener must not stop the show
            warning(f"Status listener failed: {exc}")

    def _display(self, texture: moderngl.Texture) -> None:
        """Fill the window with *texture* and swap buffers."""
        self.ctx.screen.use()
        # ctx.screen.size keeps the size the window had when the context was made.
        self.ctx.viewport = (0, 0, *glfw.get_framebuffer_size(self.window))
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)
        render_fullscreen_quad(self.ctx, "shaders/passthrough.frag", {"u_texture": texture})
        self.limiter.present(lambda: glfw.swap_buffers(self.window))

    def get_performance_stats(self) -> Optional[Dict[str, float]]:
        """Get current performance statistics."""

        if self.performance_monitor:
            return self.performance_monitor.get_stats()
        return None

    def cleanup(self) -> None:
        """Clean up resources."""
        self.running = False
        if self._awake is not None:
            self._awake.terminate()
            self._awake.wait()
            self._awake = None
        if self._fullscreen_monitor is not None:
            glfw.set_monitor_callback(None)
            self._fullscreen_monitor = None

        audio = self.audio_output
        if self.runner is not None:
            audio = self.runner.source
            if self.runner.playback is not None:
                self.runner.playback.stop()
            self.runner.release()
            self.runner = None
        if audio is not None:
            audio.stop()

        # Clean up targets and the shader cache
        from oblique.core.renderer import cleanup_shader_cache, cleanup_texture_cache

        cleanup_texture_cache()

        cleanup_shader_cache()

        if self.window is not None:
            glfw.terminate()
