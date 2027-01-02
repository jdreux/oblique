"""The frame loop's one step, shared by ``oblique live`` and offline rendering.

:class:`FrameRunner` draws one frame per :meth:`~FrameRunner.step`: it reads the clock, opens the
frame, ticks the patch, renders it and copies the result into :attr:`~FrameRunner.present`. The
output stage (:mod:`oblique.core.output_stage`) then dims that for ``master.level`` and blackout.
A patch with scenes (:mod:`oblique.core.scenes`) is drawn by the scene shown, and during a fade by
two, mixed on their way into ``present``.
Showing or saving the outcome is up to the caller, and so is the pace (see :mod:`oblique.core.pacing`).

In live mode an error in the patch leaves the last good picture in ``present``. Offline it is raised.
"""

from __future__ import annotations

import sysconfig
import time
import traceback
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import moderngl

from oblique.control.ramps import Ramps
from oblique.core import profiler, renderer, scenes
from oblique.core.errors import ObliqueError, format_error
from oblique.core.frame import FrameContext, GearTime, Mode, begin_frame, end_frame, last_serial, unframed_context
from oblique.core.logger import debug, error, warning
from oblique.core.output_stage import OutputStage
from oblique.core.pacing import FrameIntervals
from oblique.core.param_store import active_store
from oblique.core.paths import package_root
from oblique.core.profiler import Profiler
from oblique.core.targets import DEFAULT_FORMAT, Target

if TYPE_CHECKING:
    from oblique.core.oblique_patch import ObliquePatch
    from oblique.core.param_store import ParamStore
    from oblique.core.playback import AudioPlayback
    from oblique.inputs.audio.core.base_audio_input import BaseAudioInput
    from oblique.modules.core.base_av_module import BaseAVModule

_PRESENT_SHADER = "shaders/present.frag"
_FADE_SHADER = "shaders/crossfade.frag"
_STILL_FRAMES = 3  # for a change to a show that stands still: what a patch does with the frame before settles
_MAX_LIVE_DT = 0.1  # seconds; a stall is not one long step for what moves with dt
_STDLIB = Path(sysconfig.get_path("stdlib"))
# Engine code that calls into patches, modules and operators. An error is seldom its fault.
_ENGINE_PATHS = tuple(
    package_root() / path
    for path in ("core", "modules/core/base_av_module.py", "processing/base_processing_operator.py")
)


class Clock(Protocol):
    fps: float  # nominal frame rate

    def next(self) -> tuple[float, float]:
        """The time of the next frame and the seconds since the one before it."""
        ...


class OfflineClock:
    """Frame ``i`` is at ``start + i / fps``, however long it takes to draw."""

    def __init__(self, start: float, fps: float) -> None:
        self.fps = float(fps)
        self.seek(start)

    def seek(self, t: float, dt: float | None = None) -> None:
        """Put the next frame at *t*, *dt* seconds (default ``1 / fps``) after the one before it."""
        self._start = t
        self._first_dt = 1.0 / self.fps if dt is None else dt
        self._count = 0

    def next(self) -> tuple[float, float]:
        t = self._start + self._count / self.fps
        dt = 1.0 / self.fps if self._count else self._first_dt
        self._count += 1
        return t, dt


class LiveClock:
    """
    Real time since the first frame. *now* returns the time in seconds and never goes back.

    ``dt`` is at most 0.1 s, also after a stall. The first frame is at *first*, 0 unless another
    clock ran before.
    """

    def __init__(self, fps: float = 60.0, now: Callable[[], float] = time.perf_counter, first: float = 0.0) -> None:
        self.fps = float(fps)
        self._now = now
        self._start: float | None = None
        self._last_t = first

    def next(self) -> tuple[float, float]:
        now = self._now()
        if self._start is None:
            self._start = now - self._last_t
            return self._last_t, 1.0 / self.fps
        t = now - self._start
        dt = min(t - self._last_t, _MAX_LIVE_DT)
        self._last_t = t
        return t, dt


@dataclass
class Hold:
    """Where a show stands still, which :func:`oblique.core.playback.hold` and ``go_on`` begin and end."""

    t: float
    audio_time: float
    sounded: bool  # a sound was playing, or had ended
    ended: bool = False
    due: int = 0  # frames to draw, as something has changed


class AudioClock:
    """
    Time taken from the sound that is playing, so that the picture does not drift from it.

    *position* gives where playback is in seconds, or ``None`` once it is over (see
    :meth:`oblique.core.playback.AudioPlayback.position`). While it plays, ``t`` is that position,
    and stands still with it, without ever going back. From then on ``t`` moves on from where it
    was in real time, by *now*. ``dt`` is at most 0.1 s. Playback starts at *first*.
    """

    def __init__(
        self,
        position: Callable[[], float | None],
        fps: float = 60.0,
        now: Callable[[], float] = time.perf_counter,
        first: float = 0.0,
    ) -> None:
        self.fps = float(fps)
        self._first = first
        self._position = position
        self._now = now
        self._previous: tuple[float, float] | None = None  # t and now of the last frame

    def next(self) -> tuple[float, float]:
        now = self._now()
        position = self._position()
        if self._previous is None:
            t, dt = self._first if position is None else position, 1.0 / self.fps
        else:
            last_t, last_now = self._previous
            t = last_t + (now - last_now) if position is None else max(last_t, position)
            dt = min(t - last_t, _MAX_LIVE_DT)
        self._previous = (t, now)
        return t, dt


@dataclass(frozen=True)
class FrameStats:
    """
    CPU time spent in one step, and how evenly frames have reached the screen, in milliseconds.

    The interval figures cover the frames presented before this step and are zero offline
    (see :class:`~oblique.core.pacing.FrameIntervals`).
    """

    frame_ms: float  # the whole step
    tick_ms: float  # the patch's tick; 0 if it raised
    render_ms: float  # the root module's render; 0 if it raised
    interval_p50_ms: float = 0.0
    interval_p99_ms: float = 0.0
    dropped: int = 0  # frames since the start that stayed on screen too long
    audio_lag_ms: float = 0.0  # live device: estimated input plus output latency, 0 if unknown


@dataclass(frozen=True)
class StepResult:
    # The picture to show: present (this frame, or the last good one after an error or while frozen),
    # after the output stage
    texture: moderngl.Texture
    frame: FrameContext
    error: ObliqueError | None
    stats: FrameStats


class FrameRunner:
    """Draws the frames of one patch.

    ``patch``, ``clock``, ``source`` and ``size`` may be replaced between steps. ``profiler`` times
    the steps once it is enabled. Live, ``playback`` is what plays the source, if anything, and
    ``av_offset`` (seconds) shifts what frames hear: positive makes the picture react earlier.
    ``gear`` is the musical time that the next frame gets, from whoever follows a MIDI clock.
    ``observer``, if set, makes a context that each live frame is drawn in, after it is opened.
    ``last`` is the result of the last step, ``None`` before the first. ``stage`` holds blackout and
    freeze; ``to_initial_scene``, if set, is called by :meth:`panic`. ``scenes`` is where
    :meth:`go` has got to; ``scene_ramps``, if set, morphs a scene's preset and is advanced by
    whoever set it.

    Parameters
    ----------
    patch:
        The patch to draw.
    clock:
        Gives each frame its time.
    source:
        The audio the picture follows. Offline it is advanced to each frame's time. Live, capture
        advances a device; a file is made readable as far as each frame hears, silent past its
        end. ``None`` for a patch without sound. The caller starts and stops it.
    store:
        The live parameter values, for code that holds only the runner.
    seed:
        Seed of the frames' random numbers.
    mode:
        ``live`` survives errors in the patch, ``offline`` raises them.
    ctx:
        The GL context to draw with, already passed to :func:`oblique.core.renderer.set_ctx`.
    size:
        Width and height to draw at, in pixels.
    """

    def __init__(
        self,
        patch: ObliquePatch,
        clock: Clock,
        source: BaseAudioInput | None = None,
        store: ParamStore | None = None,
        seed: int = 0,
        mode: Mode = "live",
        *,
        ctx: moderngl.Context,
        size: tuple[int, int],
    ) -> None:
        self.scenes = scenes.SceneState()
        self.hold: Hold | None = None  # while the show stands still
        self.patch = patch
        self.clock = clock
        self.source = source
        self.playback: AudioPlayback | None = None
        self.av_offset = 0.0
        self.gear: GearTime | None = None
        self.scene_ramps: Ramps | None = None
        self.observer: Callable[[], AbstractContextManager[None]] | None = None
        self._own_ramps: tuple[ParamStore, Ramps] | None = None
        self._still: Target | None = None  # what a fade starts from when it interrupted another
        self.store = store
        self.seed = seed
        self.mode: Mode = mode
        self.ctx = ctx
        self.size = size
        self.last: StepResult | None = None
        self._drawn_size = size
        self._index = 0
        self._last_frame = replace(unframed_context(), dt=1.0 / clock.fps, fps=clock.fps, seed=seed, mode=mode)
        # Filled by presented(). Whoever shows the frames may set the display's period.
        self.intervals = FrameIntervals(1.0 / clock.fps)
        # A window's own framebuffer, or the empty one of a context without a window.
        self._default_fbo = ctx.screen or ctx.detect_framebuffer(0)
        self._pool = renderer.target_pool()
        self.profiler = Profiler(ctx, self._pool)
        self._present = self._new_present()
        self._present.fbo.use()
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        self._default_fbo.use()
        self.stage = OutputStage(ctx, self._pool)
        self.to_initial_scene: Callable[[], None] | None = self._return_to_initial_scene

    @property
    def patch(self) -> ObliquePatch:
        return self._patch

    @patch.setter
    def patch(self, patch: ObliquePatch) -> None:
        previous = getattr(self, "_patch", None)
        self._patch = patch
        if previous is None:
            self.scenes.reset(patch)
        elif previous is not patch:
            self.scenes.adopt(patch, last_serial() + 1)
        # Errors reported since the last good frame. A new patch reports its own, even the same one.
        self._reported: set[tuple[str, str | None, int | None]] = set()
        self.redraw()

    def put_back(self, patch: ObliquePatch, state: scenes.SceneState) -> None:
        """Undo setting :attr:`patch`: show *patch* again, with ``scenes`` as they were then."""
        self._patch, self.scenes = patch, state

    @property
    def last_t(self) -> float:
        """The time of the last frame, 0 before the first."""
        return self.last.frame.t if self.last is not None else 0.0

    @property
    def source(self) -> BaseAudioInput | None:
        return self._source

    @source.setter
    def source(self, source: BaseAudioInput | None) -> None:
        self._source = source
        self._file_audio_time = float("-inf")  # never goes back in one file

    @property
    def present(self) -> moderngl.Texture:
        """The last good picture, black before the first. Belongs to the runner, until the next step.

        It is the picture before the output stage: neither ``master.level`` nor a blackout shows in it.
        """
        return self._present.texture

    @property
    def scene(self) -> str | None:
        """The scene shown, or on its way. ``None`` for a patch without scenes."""
        return self.scenes.target

    def go(self, name: str, fade_s: float | None = None, curve: str = "smooth") -> None:
        """Fade to the scene *name* from the next frame on, over *fade_s* seconds of patch time.

        *fade_s* defaults to the scene's own, else 1; 0 switches at once. *curve* is ``smooth`` or
        ``linear``. The scene's preset, if any, morphs over the same time. Asking for the scene that
        is shown or on its way does nothing. A fade that is interrupted turns back, or for a third
        scene goes on from the picture as it was.

        Raises :class:`~oblique.core.errors.ObliqueError` with ``SCENE_NOT_FOUND``, which lists the
        scenes, or with what is wrong with the scene's preset.
        """
        if self.hold is not None:
            fade_s = 0.0  # no time passes for a fade
        self.scenes.request(self.patch, name, fade_s, curve)
        self.redraw()

    def start_scene(self, name: str) -> None:
        """Start on the scene *name* without a fade or its preset, also after :meth:`restart`."""
        scenes.find_scene(self.patch, name)
        self.scenes.home = name
        self.scenes.reset(self.patch)

    def prewarm(self) -> None:
        """Draw every scene once and keep only what was compiled and loaded, so a first fade does not stall.

        Call it before the first frame. It does not raise: a broken scene reports when it is shown.
        """
        if not self.patch.scenes:
            return
        frame = replace(self._last_frame, t=0.0, audio_time=0.0)
        with scenes.running(None):
            for name, scene in self.patch.scenes.items():
                self._default_fbo.use()
                self.ctx.viewport = (0, 0, *self.size)
                try:
                    begin_frame(frame)
                    try:
                        output = scene.module.render_texture(self.ctx, *self.size, 0.0)
                        self._copy_to_present(output, output, 0.5)  # compiles the fade shader
                    finally:
                        end_frame()
                except Exception as exc:
                    warning(f"Scene '{name}' could not be drawn: {format_error(_as_oblique_error(exc))}")
        for module in self.patch.modules:
            module.release_history()
        self._present.fbo.clear(0.0, 0.0, 0.0, 1.0)
        self._default_fbo.use()

    def restart(self, clock: Clock) -> None:
        """Begin another run: the next frame is number 0, on *clock*."""
        self.clock = clock
        self._index = 0
        self._file_audio_time = float("-inf")
        self.scenes.reset(self.patch)

    def redraw(self) -> None:
        """Say that something has changed that the picture should show, also if the show stands still."""
        if self.hold is not None:
            self.hold.due = _STILL_FRAMES

    def step(self) -> StepResult:
        """Draw the next frame, or none in a show that stands still, which returns the last one again.

        Raises :class:`~oblique.core.errors.ObliqueError` for an error in the patch when offline.
        In live mode the result carries it.
        """
        started = time.perf_counter()
        hold = self.hold if self.last is not None else None
        if hold is not None:
            if not hold.due and self.size == self._drawn_size:
                return self._stand_still()
            hold.due = max(0, hold.due - 1)
            t, dt = hold.t, 0.0
        else:
            t, dt = self.clock.next()
        self._drawn_size = self.size
        if self.mode == "offline" and self.source is not None:
            self.source.advance_to(t)
        frame = FrameContext(
            index=self._index,
            t=t,
            dt=dt,
            fps=self.clock.fps,
            audio_time=self._audio_time(t) if hold is None else hold.audio_time,
            seed=self.seed,
            mode=self.mode,
            audio_delay=max(0.0, -self.av_offset) if self._hears_a_device() else 0.0,
            gear=self.gear if hold is None else self.last.frame.gear,
        )
        self._index += 1
        self._last_frame = frame

        # An error may have left any framebuffer bound.
        self._default_fbo.use()
        self.ctx.viewport = (0, 0, *self.size)

        failure: ObliqueError | None = None
        tick_ms = render_ms = 0.0
        try:
            self._advance_scenes(dt)
            begin_frame(frame)
            try:
                observed = nullcontext() if self.observer is None else self.observer()
                with self.profiler.frame(), scenes.running(self), observed:
                    tick_ms, render_ms = self._draw(t)
            finally:
                end_frame()
        except Exception as exc:
            failure = _as_oblique_error(exc)
            if self.mode == "offline":
                if failure is exc:
                    raise
                raise failure from exc
            self._report(failure, exc)
        else:
            self._reported.clear()

        # Also after an error: a blackout has to work when the patch does not. Its fade goes on by a
        # nominal frame while patch time stands still, as it does when the sound stalls.
        picture = self._to_stage(dt)
        p50, p99 = self.intervals.percentiles_ms()
        frame_ms = (time.perf_counter() - started) * 1000.0
        stats = FrameStats(frame_ms, tick_ms, render_ms, p50, p99, self.intervals.dropped, self._audio_lag() * 1000.0)
        self.last = StepResult(picture, frame, failure, stats)
        return self.last

    def _stand_still(self) -> StepResult:
        """The last frame again. A blackout and the level work on."""
        self._default_fbo.use()
        self.last = replace(self.last, texture=self._to_stage(0.0))
        return self.last

    def _to_stage(self, dt: float) -> moderngl.Texture:
        store = self.store if self.store is not None else active_store()
        picture = self.stage.apply(
            self.present, store, dt if dt > 0 else 1.0 / self.clock.fps, strict=self.mode == "offline"
        )
        self._default_fbo.use()
        return picture

    def panic(self) -> None:
        """Black out at once, forget what the persistent targets hold, and go to the initial scene.

        It also ends a freeze. The blackout stays until it is released. Call it between two frames.
        """
        self.stage.blackout(True, 0.0)
        self.stage.frozen = False
        self._pool.clear_persistent()
        self._present.fbo.clear(0.0, 0.0, 0.0, 1.0)
        self._default_fbo.use()
        if self.to_initial_scene is not None:
            self.to_initial_scene()
        self.redraw()

    def try_out(self, patch: ObliquePatch) -> None:
        """Draw two frames of *patch* at a quarter of the width and height and keep nothing of them.

        They follow the last frame in number and time, and hear what it heard: the clock, the audio
        and ``present`` are not touched. Raises :class:`~oblique.core.errors.ObliqueError` if either
        fails. Every scene is drawn so, and its preset read. *patch* itself has then been through two
        frames, so do not show it.
        """
        last = self._last_frame
        width, height = (max(1, side // 4) for side in self.size)
        with self._pool.scratch(), scenes.running(None):
            try:
                for name in patch.scenes or ():
                    scenes.check_scene_preset(patch, name)
                for i in (0, 1):
                    frame = replace(last, index=self._index + i, t=last.t + i * last.dt)
                    self.ctx.viewport = (0, 0, width, height)
                    begin_frame(frame)
                    try:
                        if patch.scenes:
                            for scene in patch.scenes.values():
                                scene.module.render_texture(self.ctx, width, height, frame.t)
                        else:
                            self._tick(patch, frame.t).render_texture(self.ctx, width, height, frame.t)
                    finally:
                        end_frame()
            except Exception as exc:
                failure = _as_oblique_error(exc)
                if failure is exc:
                    raise
                raise failure from exc
            finally:
                self._default_fbo.use()  # not one that is about to be released

    def presented(self) -> None:
        """Say that the last step's picture has just reached the screen."""
        self.intervals.presented(time.perf_counter())

    def release(self) -> None:
        """Free the runner's targets."""
        self.stage.release()
        self._release_present()
        if self._still is not None:
            self._pool.release(self._still)
            self._still = None
        if self._own_ramps is not None:
            self._own_ramps[1].close()
            self._own_ramps = None

    @staticmethod
    def _tick(patch: ObliquePatch, t: float) -> BaseAVModule:
        with profiler.cpu("tick"):
            return patch.tick(t)

    def _hears_a_device(self) -> bool:
        return self.mode == "live" and self.source is not None and self.source.is_live

    def _audio_time(self, t: float) -> float:
        """
        How far a frame at *t* may hear.

        Offline that is *t*. Live from a device it is what has been captured, less the delay a
        negative ``av_offset`` asks for. Live from a file it is what is coming out of the speakers,
        or *t* when nothing plays, plus ``av_offset``, and it never goes back.
        """
        if self.mode != "live" or self.source is None:
            return t
        if self.source.is_live:
            return self.source.timeline.head_time + min(0.0, self.av_offset)
        heard = self.playback.heard() if self.playback is not None else None
        self._file_audio_time = max(self._file_audio_time, (t if heard is None else heard) + self.av_offset)
        self.source.hear_up_to(self._file_audio_time)
        return self._file_audio_time

    def _audio_lag(self) -> float:
        """Seconds the picture of a live device trails the sound by, as far as is known."""
        if not self._hears_a_device():
            return 0.0
        output = self.playback.latency if self.playback is not None else 0.0
        return getattr(self.source, "input_latency", 0.0) + output

    def _new_present(self) -> Target:
        # Linear, for a window that shows it at another size. A copy at the same size is exact either way.
        return self._pool.create(*self.size, DEFAULT_FORMAT, moderngl.LINEAR)

    def _draw(self, t: float) -> tuple[float, float]:
        """Tick and render the frame at *t* into present. Returns the milliseconds of each."""
        began = time.perf_counter()
        below = None
        if self.patch.scenes:
            module = self.patch.scenes[self.scenes.current].module
            if self.scenes.previous is not None:
                below = self.patch.scenes[self.scenes.previous].module
        else:
            module = self._tick(self.patch, t)
        ticked = time.perf_counter()
        under = None
        if below is not None:
            under = below.render_texture(self.ctx, *self.size, t)
        elif self.scenes.still:
            under = self._still.texture
        output = module.render_texture(self.ctx, *self.size, t)
        render_ms = (time.perf_counter() - ticked) * 1000.0
        if not self.stage.frozen:
            self._copy_to_present(output, under, self.scenes.mix)
        return (ticked - began) * 1000.0, render_ms

    def _advance_scenes(self, dt: float) -> None:
        """Move a fade on, before the frame is opened."""
        if not self.patch.scenes:
            return
        if self._own_ramps is not None:
            self._own_ramps[1].advance(dt)
        entered = self.scenes.advance(dt, last_serial() + 1)
        if (unused_since := self.scenes.due()) is not None:
            for module in self.patch.modules:
                if not module.rendered_since(unused_since):
                    module.release_history()
        if entered is None:
            return
        name, seconds, hold = entered
        if hold:
            self._hold_still()
        self._load_scene_preset(name, seconds)

    def _load_scene_preset(self, name: str, morph_s: float) -> None:
        store = self.store if self.store is not None else active_store()
        if store is None:
            return
        ramps = self.scene_ramps
        if ramps is None:
            if self._own_ramps is None or self._own_ramps[0] is not store:
                if self._own_ramps is not None:
                    self._own_ramps[1].close()
                self._own_ramps = store, Ramps(store)
            ramps = self._own_ramps[1]
        scenes.load_scene_preset(self.patch, name, store, ramps, morph_s)

    def _hold_still(self) -> None:
        """Keep the picture of present for a fade to start from."""
        size = self._present.texture.size
        if self._still is None or self._still.texture.size != size:
            if self._still is not None:
                self._pool.release(self._still)
            self._still = self._pool.create(*size, DEFAULT_FORMAT, moderngl.LINEAR)
        self._still.fbo.use()
        self.ctx.viewport = (0, 0, *size)
        renderer.render_fullscreen_quad(
            self.ctx, _PRESENT_SHADER, {"u_texture": self._present.texture, "u_resolution": size}
        )
        self._default_fbo.use()
        self.ctx.viewport = (0, 0, *self.size)

    def _return_to_initial_scene(self) -> None:
        if self.patch.scenes:
            self.scenes.reset(self.patch, self.patch.initial)
            self._load_scene_preset(self.patch.initial, 0.0)

    def _copy_to_present(
        self, output: moderngl.Texture, under: moderngl.Texture | None = None, mix: float = 1.0
    ) -> None:
        """Copy *output* into present, or *mix* of it over *under*."""
        # The size changes only now, so that the last good picture outlives a resize.
        resized = self._present.texture.size != self.size
        target = self._new_present() if resized else self._present
        target.fbo.use()
        self.ctx.viewport = (0, 0, *self.size)
        try:
            shader, uniforms = _PRESENT_SHADER, {"u_texture": output, "u_resolution": self.size}
            if under is not None:
                shader = _FADE_SHADER
                uniforms = {"u_from": under, "u_to": output, "u_mix": mix, "u_resolution": self.size}
            with profiler.gpu("engine", 0, "present", *self.size), profiler.cpu("present"):
                renderer.render_fullscreen_quad(self.ctx, shader, uniforms)
        except BaseException:
            if resized:
                self._pool.release(target)
            raise
        finally:
            self._default_fbo.use()  # leave none of the runner's own framebuffers bound, as one may be released
        if resized:
            self._release_present()
            self._present = target

    def _release_present(self) -> None:
        self._pool.release(self._present)

    def _report(self, failure: ObliqueError, cause: Exception) -> None:
        """Log an error once, until a good frame has been drawn."""
        key = (failure.code, failure.file, failure.line)
        if key in self._reported:
            return
        self._reported.add(key)
        error(f"Drawing the patch failed; the last good picture stays. {format_error(failure)}")
        debug("".join(traceback.format_exception(cause)))


def _as_oblique_error(exc: Exception) -> ObliqueError:
    if isinstance(exc, ObliqueError):
        if exc.file is None:
            exc.file, exc.line = _fault_location(exc)
        return exc
    file, line = _fault_location(exc)
    name = type(exc).__name__
    return ObliqueError("PATCH_TICK_FAILED", f"{name}: {exc}", "Fix the line shown.", file, line, {"exception": name})


def _fault_location(exc: Exception) -> tuple[str, int]:
    """The innermost file and line of patch, module or operator code, or else the innermost of all."""
    places = [(frame.f_code.co_filename, line) for frame, line in traceback.walk_tb(exc.__traceback__)]
    return next((place for place in reversed(places) if _is_author_code(place[0])), places[-1])


def _is_author_code(filename: str) -> bool:
    path = Path(filename)
    if path.is_relative_to(package_root()):
        return not any(path.is_relative_to(engine) for engine in _ENGINE_PATHS)
    is_library = path.is_relative_to(_STDLIB) or "site-packages" in path.parts
    return not is_library and not filename.startswith("<")
