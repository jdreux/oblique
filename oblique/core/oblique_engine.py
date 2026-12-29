"""Core runtime for Oblique.

This module hosts :class:`ObliqueEngine`, the high level coordinator that ties
audio inputs, processing operators and shader based AV modules together.  The
engine drives the classic Oblique flow of **Input → Processing → AV Module →
Output**, rendering the final composition to screen.

The current implementation targets Apple Silicon and assumes an OpenGL 3.3 /
GLSL 330 context provided by macOS' Metal backed driver.  Other platforms have
not been tested.
"""

from collections.abc import Callable
from typing import Dict, Literal, Optional

import glfw  # type: ignore
import moderngl

from oblique.core.av_config import stored_offset_ms
from oblique.core.logger import debug, error, info, warning
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.pacing import FrameLimiter
from oblique.core.performance_monitor import PerformanceMonitor
from oblique.core.playback import AudioPlayback, output_device_name
from oblique.core.renderer import render_fullscreen_quad
from oblique.core.runner import AudioClock, FrameRunner, LiveClock, StepResult
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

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
    width: int, height: int, monitor: Optional[int], pixel_density: PixelDensity, render_scale: float
) -> tuple[int, int]:
    """:func:`render_size` of the window the engine is going to open, for building its patch.

    A hidden window of the same size on the same monitor is asked, then closed.
    """
    window = _open_window(width, height, "Oblique", monitor, visible=False)
    try:
        return render_size(window, pixel_density, render_scale)
    finally:
        glfw.destroy_window(window)


def _open_window(
    width: int, height: int, title: str, monitor: Optional[int], visible: bool = True
) -> "glfw._GLFWwindow":
    """Open a window with an OpenGL 3.3 core context, centred on *monitor* if one is given."""
    if not glfw.init():
        raise RuntimeError("Failed to initialize GLFW")

    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.VISIBLE, visible)

    # Create windowed window (not fullscreen)
    window = glfw.create_window(width, height, title, None, None)
    if not window:
        glfw.terminate()
        raise RuntimeError("Failed to create GLFW window")

    # Position window on specified monitor if requested
    if monitor is not None:
        monitors = glfw.get_monitors()
        if 0 <= monitor < len(monitors):
            monitor_obj = monitors[monitor]
            # Get monitor position and work area
            monitor_pos = glfw.get_monitor_pos(monitor_obj)
            work_area = glfw.get_monitor_workarea(monitor_obj)

            # Center the window on the monitor
            x = monitor_pos[0] + (work_area[2] - width) // 2
            y = monitor_pos[1] + (work_area[3] - height) // 2

            glfw.set_window_pos(window, x, y)
            debug(f"Positioned window on monitor {monitor} at ({x}, {y})")
        else:
            warning(f"Monitor {monitor} not found. Using default position.")
            debug(f"Available monitors: {len(monitors)}")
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
        hot_reload_shaders: bool = False,
        monitor: Optional[int] = None,
        pixel_density: PixelDensity = 1,
        render_scale: float = 1.0,
        vsync: bool = True,
        av_offset_ms: Optional[float] = None,
    ):
        """
        Initialize the Oblique engine with a patch and display settings.

        Args:
            patch: The ObliquePatch containing modules and inputs
            width: Window width in pixels
            height: Window height in pixels
            title: Window title
            target_fps: Target frame rate for rendering
            hot_reload_shaders: Reload shaders from disk every frame
            monitor: Monitor index to open window on (None for default)
            pixel_density: Pixels drawn per logical window pixel, or ``auto``; see :func:`render_size`
            render_scale: Factor on that size
            vsync: Present frames in step with the display's refresh
            av_offset_ms: How much earlier the picture reacts to the sound. None for the value
                stored for the sound output by ``oblique calibrate``
        """
        self.patch = patch
        self.width = width
        self.height = height
        self.title = title
        self.target_fps = target_fps
        self.vsync = vsync
        self.limiter = FrameLimiter(target_fps, vsync)
        self.av_offset_ms = av_offset_ms
        self.hot_reload_shaders = hot_reload_shaders
        self.monitor = monitor
        self.pixel_density = pixel_density
        self.render_scale = render_scale
        # Set global shader hot reload mode
        from oblique.core.renderer import set_hot_reload_shaders

        set_hot_reload_shaders(hot_reload_shaders)

        # Performance monitoring
        self.performance_monitor = PerformanceMonitor()

        # OpenGL context
        self.window: Optional[glfw._GLFWwindow] = None
        self.ctx: Optional[moderngl.Context] = None

        # Audio handling
        self.audio_output: Optional[BaseAudioInput] = None
        self.playback: Optional[AudioPlayback] = None

        self.audio_output = patch.audio_output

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

            info(f"Starting Oblique engine with patch {self.patch}")

            if self.hot_reload_shaders:
                info("Hot shader reload enabled")

            if self.audio_output is not None:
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
        """Start the patch's audio and its playback. A file's playback then keeps the time."""
        self.audio_output.start()
        self.playback = AudioPlayback(self.audio_output)
        self.playback.start()
        offset_ms = self.av_offset_ms
        if offset_ms is None:
            device = output_device_name()
            offset_ms = stored_offset_ms(device) if device else 0.0
        if offset_ms:
            info(f"Audio/video offset: {offset_ms:+g} ms")
        self.runner.playback = self.playback
        self.runner.av_offset = offset_ms / 1000.0
        if not self.audio_output.is_live:
            self.runner.clock = AudioClock(self.playback.position, self.target_fps)

    def stop(self) -> None:
        """Leave the render loop before the next frame."""
        self.running = False

    def _create_window(self) -> None:
        """Create and configure the GLFW window."""
        self.window = _open_window(self.width, self.height, self.title, self.monitor)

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
        self.runner.intervals.period = self._frame_period()

    def _frame_period(self) -> float:
        """Seconds a frame should stay on screen: a refresh of the display, longer for a lower target."""
        monitors = glfw.get_monitors()
        chosen = self.monitor is not None and 0 <= self.monitor < len(monitors)
        monitor = monitors[self.monitor] if chosen else glfw.get_primary_monitor()
        video_mode = glfw.get_video_mode(monitor) if monitor else None
        refresh = video_mode.refresh_rate if video_mode else 0
        return max(1.0 / (refresh or self.target_fps), 1.0 / self.target_fps)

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
        self.performance_monitor.end_frame()
        return result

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

        if self.playback is not None:
            self.playback.stop()

        if self.audio_output is not None:
            self.audio_output.stop()

        if self.runner is not None:
            self.runner.release()
            self.runner = None

        # Clean up targets and the shader cache
        from oblique.core.renderer import cleanup_last_good_cache, cleanup_shader_cache, cleanup_texture_cache

        cleanup_texture_cache()

        cleanup_shader_cache()
        cleanup_last_good_cache()

        if self.window is not None:
            glfw.terminate()
