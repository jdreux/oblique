"""What happens to the picture between ``present`` and the screen: ``master.level``, blackout, freeze.

The runner owns one :class:`OutputStage`. While nothing dims the picture it hands out ``present``
itself and draws nothing.
"""

from __future__ import annotations

import moderngl

from oblique.core import renderer
from oblique.core.logger import error
from oblique.core.param_store import ParamStore
from oblique.core.targets import DEFAULT_FORMAT, Target, TargetPool

LEVEL_KEY = "master.level"
BLACKOUT_FADE_S = 0.15
_OUTPUT_SHADER = "shaders/output.frag"


class OutputStage:
    """
    The state of the output, and the target it is drawn into.

    ``frozen`` asks the runner to leave ``present`` as it is. ``blacked_out`` is where the blackout
    is heading; its gain gets there over the fade, apart from ``master.level``.

    Black needs no shader. If the shader that dims the picture fails, a blackout is black at once,
    and otherwise the picture is shown as it is.
    """

    def __init__(self, ctx: moderngl.Context, pool: TargetPool) -> None:
        self.frozen = False
        self.blacked_out = False
        self._ctx = ctx
        self._pool = pool
        self._gain = 1.0
        self._fade_s = BLACKOUT_FADE_S
        self._target: Target | None = None
        self._failed = False  # the shader, when it was last drawn with

    def blackout(self, on: bool, fade_s: float = BLACKOUT_FADE_S) -> None:
        """Go to black, or back, over *fade_s* seconds of patch time; at once if it is 0."""
        self.blacked_out = on
        self._fade_s = fade_s
        if fade_s <= 0:
            self._gain = 0.0 if on else 1.0

    def prepare(self, present: moderngl.Texture) -> None:
        """Make the target and compile the shader now, so that the first blackout creates nothing.

        It does not raise for a shader that fails, which is logged.
        """
        self._dim(present, 1.0)

    def apply(
        self, present: moderngl.Texture, store: ParamStore | None, dt: float, strict: bool = False
    ) -> moderngl.Texture:
        """Let *dt* seconds of the fade pass and return the picture to show. *strict* raises if the shader fails."""
        goal = 0.0 if self.blacked_out else 1.0
        if self._gain != goal:
            step = dt / self._fade_s if self._fade_s > 0 else 1.0
            if abs(goal - self._gain) <= step + 1e-9:
                self._gain = goal
            else:
                self._gain += step if goal > self._gain else -step
        level = store.get(LEVEL_KEY) if store is not None and LEVEL_KEY in store else 1.0
        gain = self._gain * level
        if gain >= 1.0:
            # A target made before has to keep the size of the picture, or a later fade would make one.
            if self._target is not None:
                self._fit(present)
            return present
        return self._dim(present, gain, strict)

    def release(self) -> None:
        """Free the target."""
        if self._target is not None:
            self._pool.release(self._target)
            self._target = None

    def _fit(self, present: moderngl.Texture) -> Target:
        """The target, at the size of *present*."""
        if self._target is not None and self._target.texture.size != present.size:
            self.release()
        if self._target is None:
            self._target = self._pool.create(*present.size, DEFAULT_FORMAT, moderngl.LINEAR)
        return self._target

    def _dim(self, present: moderngl.Texture, gain: float, strict: bool = False) -> moderngl.Texture:
        """*present* times *gain*, or the nearest to it that can be shown."""
        target = self._fit(present)
        if gain <= 0.0:
            return self._black(target)
        previous = self._ctx.fbo
        target.fbo.use()
        try:
            self._ctx.viewport = (0, 0, *present.size)
            renderer.render_fullscreen_quad(self._ctx, _OUTPUT_SHADER, {"u_texture": present, "u_gain": gain})
        except Exception as exc:
            if strict:
                raise
            if not self._failed:  # once, until it works again
                error(f"The shader that dims the output failed. Blackout still works, without a fade. {exc}")
            self._failed = True
            return self._black(target) if self.blacked_out else present
        finally:
            if previous is not None:
                previous.use()
        self._failed = False
        return target.texture

    @staticmethod
    def _black(target: Target) -> moderngl.Texture:
        target.fbo.clear(0.0, 0.0, 0.0, 1.0)
        return target.texture
