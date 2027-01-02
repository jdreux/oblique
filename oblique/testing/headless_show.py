"""A running show without a window, for tests and for containers::

    python -m oblique.testing.headless_show projects.umbra.patch --size 320x180 --seconds 120

It runs what ``oblique live`` runs, with its control socket, drawing off screen in real time and in
silence. ``oblique ctl`` and :class:`~oblique.control.client.ControlClient` reach it like any other.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable

from oblique.control.show import Show
from oblique.core import renderer
from oblique.core.gl_context import create_headless_context
from oblique.core.logger import configure_logging
from oblique.core.oblique_patch import ObliquePatch
from oblique.core.pacing import FrameLimiter
from oblique.core.playback import play
from oblique.core.runner import Clock, FrameRunner, LiveClock, StepResult


class HeadlessEngine:
    """Stands in for :class:`~oblique.core.oblique_engine.ObliqueEngine` in :meth:`Show.run`.

    *clock* is real time by default. With *paced* false, frames are drawn as fast as they can be.
    It stops by itself after *seconds* of real time, if given. With *sound* it plays the patch's audio, and the
    picture follows that. ``render_scale`` makes the frames smaller or larger, also while it runs.
    """

    def __init__(
        self,
        patch: ObliquePatch,
        width: int = 320,
        height: int = 180,
        fps: int = 60,
        *,
        clock: Clock | None = None,
        paced: bool = True,
        seconds: float | None = None,
        sound: bool = False,
        render_scale: float = 1.0,
    ) -> None:
        self.patch = patch
        self.size = (width, height)
        self.clock = clock or LiveClock(fps)
        self.limiter = FrameLimiter(fps, vsync=False) if paced else None
        self.seconds = seconds
        self.sound = sound
        self.render_scale = render_scale
        self.running = False
        self.runner: FrameRunner | None = None

    def run(
        self,
        before_frame: Callable[[], None] | None = None,
        after_frame: Callable[[StepResult], None] | None = None,
    ) -> None:
        ctx = create_headless_context()
        renderer.set_ctx(ctx)
        source = self.patch.audio_output
        if source is not None and not source.is_started and not self.sound:
            source.start()
        self.runner = FrameRunner(self.patch, self.clock, source, ctx=ctx, size=self._scaled())
        if self.sound:
            play(self.runner, source)
        self.running = True
        ends = None if self.seconds is None else time.monotonic() + self.seconds
        try:
            while self.running and (ends is None or time.monotonic() < ends):
                if before_frame is not None:
                    before_frame()
                if not self.running:
                    break
                self.runner.size = self._scaled()
                result = self.runner.step()
                if self.limiter is not None:
                    self.limiter.present(ctx.finish)
                self.runner.presented()
                if after_frame is not None:
                    after_frame(result)
        finally:
            self.running = False
            if self.runner.playback is not None:
                self.runner.playback.stop()
            if self.runner.source is not None:
                self.runner.source.stop()
            self.runner.release()
            self.runner = None
            renderer.cleanup_texture_cache()
            renderer.cleanup_shader_cache()
            ctx.release()

    @property
    def full_size(self) -> tuple[int, int]:
        return self.size

    def _scaled(self) -> tuple[int, int]:
        width, height = (max(1, round(side * self.render_scale)) for side in self.size)
        return width, height

    def stop(self) -> None:
        self.running = False


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a patch off screen, with its control socket")
    parser.add_argument("patch")
    parser.add_argument("--size", default="320x180", help="Width and height in pixels (default: 320x180)")
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--seconds", type=float, default=None, help="Stop after this long (default: never)")
    parser.add_argument("--hot-reload", action="store_true", help="Reload the patch and shaders when files change")
    parser.add_argument("--with-agent", action="store_true", help="Let an agent change the show")
    args = parser.parse_args()
    width, height = map(int, args.size.split("x"))
    configure_logging("INFO", log_to_file=False)
    with Show(args.patch, agent=args.with_agent) as show:
        loaded = show.load((width, height))
        engine = HeadlessEngine(loaded.patch, width, height, args.fps, seconds=args.seconds)
        try:
            show.run(engine, python=args.hot_reload, shaders=args.hot_reload, sound=False)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
