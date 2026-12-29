"""Core runtime for Oblique.

This module hosts :class:`ObliqueEngine`, the high level coordinator that ties
audio inputs, processing operators and shader based AV modules together.  The
engine drives the classic Oblique flow of **Input → Processing → AV Module →
Output**, rendering the final composition to screen.

The current implementation targets Apple Silicon and assumes an OpenGL 3.3 /
GLSL 330 context provided by macOS' Metal backed driver.  Other platforms have
not been tested.
"""

import threading
import time
from collections.abc import Callable
from typing import Dict, Literal, Optional

import glfw  # type: ignore
import moderngl
import sounddevice as sd

from oblique.core.logger import debug, error, info, warning
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.performance_monitor import PerformanceMonitor
from oblique.core.renderer import render_fullscreen_quad
from oblique.core.runner import FrameRunner, LiveClock, StepResult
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
    shaders produce the visuals.  Audio playback is managed in a separate thread.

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
        """
        self.patch = patch
        self.width = width
        self.height = height
        self.title = title
        self.target_fps = target_fps
        self.frame_duration = 1.0 / target_fps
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
        self.audio_thread: Optional[threading.Thread] = None

        self.audio_output = patch.audio_output

        # False stops the audio thread and the render loop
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
            after_frame: Called with the result once a frame is on screen. Without it, performance
                is logged every 60 frames
        """
        try:
            # Setup window and OpenGL context
            self._create_window()
            self.running = True

            info(f"Starting Oblique engine with patch {self.patch}")

            if self.hot_reload_shaders:
                info("Hot shader reload enabled")

            if self.audio_output is not None:
                self.audio_output.start()
                self.audio_thread = threading.Thread(
                    target=self._audio_stream_playback,
                    args=(self.audio_output,),
                    daemon=True,
                )
                self.audio_thread.start()

            while not glfw.window_should_close(self.window):
                if before_frame is not None:
                    before_frame()
                if not self.running:
                    break

                frame_start = time.time()
                result = self._show_next_frame()
                if after_frame is not None:
                    after_frame(result)
                else:
                    self.performance_monitor.print_stats(every_n_frames=60)

                # Frame rate limiting
                sleep_time = self.frame_duration - (time.time() - frame_start)
                if sleep_time > 0:
                    time.sleep(sleep_time)

        except Exception as e:
            error(f"Error in Oblique engine: {e}")
            raise
        finally:
            self.cleanup()

    def stop(self) -> None:
        """Leave the render loop before the next frame."""
        self.running = False

    def _create_window(self) -> None:
        """Create and configure the GLFW window."""
        self.window = _open_window(self.width, self.height, self.title, self.monitor)

        glfw.make_context_current(self.window)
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

    def _audio_stream_playback(self, audio_input: BaseAudioInput) -> None:
        """
        Streams audio from AudioDeviceInput in real-time using sounddevice.
        Runs in a separate thread.
        """

        samplerate = audio_input.sample_rate
        channels = audio_input.num_channels
        chunk_size = audio_input.chunk_size

        info(
            f"[AUDIO] Streaming audio from {audio_input.device_name} at {samplerate} Hz with {channels} channels, "
            f"chunk size: {chunk_size} samples ({chunk_size / samplerate * 1000:.1f}ms)"
        )

        try:
            with sd.OutputStream(
                samplerate=samplerate,
                channels=channels,
                dtype="float32",
                blocksize=chunk_size,
                latency="low",  # Match input latency mode
            ) as stream:
                # Timing monitoring for buffer underruns
                last_chunk_time = time.time()
                expected_interval = chunk_size / samplerate
                buffer_underruns = 0
                consecutive_underruns = 0
                chunks_processed = 0
                # The input's timeline moves only once a chunk has gone out.
                next_chunk = getattr(audio_input, "next_chunk", audio_input.read)
                played = getattr(audio_input, "played", None)

                while self.running:
                    try:
                        chunk = next_chunk()

                        # Check if we got a zero chunk (no audio data)
                        if chunk.shape[0] == 0:
                            break  # End of file

                        # Ensure chunk is the right shape and type
                        if chunk.shape[1] != channels:
                            # If we have more channels than expected, take the first ones
                            chunk = chunk[:, :channels]

                        # Write to stream with error handling
                        stream.write(chunk.astype("float32"))
                        if played is not None:
                            played(chunk)
                        chunks_processed += 1

                        # Monitor timing for buffer underruns
                        current_time = time.time()
                        actual_interval = current_time - last_chunk_time

                        # Log progress every 100 chunks
                        if chunks_processed % 100 == 0:
                            current_latency = actual_interval * 1000  # Convert to milliseconds
                            debug(f"[AUDIO] Processed {chunks_processed} chunks, latency: {current_latency:.1f}ms")
                        if actual_interval > expected_interval * 1.2:  # Allow some tolerance
                            buffer_underruns += 1
                            consecutive_underruns += 1
                            if consecutive_underruns >= 10:  # Log after 3 consecutive underruns
                                warning(
                                    f"[AUDIO] Sustained buffer underruns detected (total: {buffer_underruns}). "
                                    f"Last expected: {expected_interval * 1000:.1f}ms, "
                                    f"actual: {actual_interval * 1000:.1f}ms"
                                )
                                consecutive_underruns = 0
                        else:
                            consecutive_underruns = 0

                        last_chunk_time = current_time

                    except Exception as e:
                        error(f"[AUDIO ERROR] Failed to process chunk: {e}")
                        # Small delay to prevent tight error loops
                        time.sleep(0.001)

                info(f"[AUDIO] Playback loop ended. Processed {chunks_processed} chunks total.")

        except Exception as e:
            error(f"[AUDIO ERROR] Stream setup failed: {e}")

    def _show_next_frame(self) -> StepResult:
        """Draw one frame, put it on screen and handle window events."""
        if self.runner is None:
            raise RuntimeError("OpenGL context not initialized")

        self.performance_monitor.begin_frame()
        self.runner.size = render_size(self.window, self.pixel_density, self.render_scale)
        result = self.runner.step()
        self._display(result.texture)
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
        glfw.swap_buffers(self.window)

    def get_performance_stats(self) -> Optional[Dict[str, float]]:
        """Get current performance statistics."""

        if self.performance_monitor:
            return self.performance_monitor.get_stats()
        return None

    def cleanup(self) -> None:
        """Clean up resources."""
        self.running = False

        if self.audio_output is not None:
            self.audio_output.stop()

        if self.audio_thread is not None and self.audio_thread.is_alive():
            self.audio_thread.join(timeout=1.0)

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
