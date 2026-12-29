"""What happens to the picture between ``present`` and the screen: ``master.level``, blackout, freeze.

The runner owns one :class:`OutputStage`. While nothing dims the picture it hands out ``present``
itself and draws nothing.
"""

from __future__ import annotations

import moderngl

from oblique.core import renderer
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
    """

    def __init__(self, ctx: moderngl.Context, pool: TargetPool) -> None:
        self.frozen = False
        self.blacked_out = False
        self._ctx = ctx
        self._pool = pool
        self._gain = 1.0
        self._fade_s = BLACKOUT_FADE_S
        self._target: Target | None = None

    def blackout(self, on: bool, fade_s: float = BLACKOUT_FADE_S) -> None:
        """Go to black, or back, over *fade_s* seconds of patch time; at once if it is 0."""
        self.blacked_out = on
        self._fade_s = fade_s
        if fade_s <= 0:
            self._gain = 0.0 if on else 1.0

    def prepare(self, present: moderngl.Texture) -> None:
        """Make the target and compile the shader now, so that the first blackout creates nothing."""
        self._draw(present, 1.0)

    def apply(self, present: moderngl.Texture, store: ParamStore | None, dt: float) -> moderngl.Texture:
        """Let *dt* seconds of the fade pass and return the picture to show."""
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
            if self._target is not None and self._target.texture.size != present.size:
                self._draw(present, gain)
            return present
        return self._draw(present, gain)

    def release(self) -> None:
        """Free the target."""
        if self._target is not None:
            self._pool.release(self._target)
            self._target = None

    def _draw(self, present: moderngl.Texture, gain: float) -> moderngl.Texture:
        if self._target is not None and self._target.texture.size != present.size:
            self.release()
        if self._target is None:
            self._target = self._pool.create(*present.size, DEFAULT_FORMAT, moderngl.LINEAR)
        previous = self._ctx.fbo
        self._target.fbo.use()
        try:
            self._ctx.viewport = (0, 0, *present.size)
            renderer.render_fullscreen_quad(self._ctx, _OUTPUT_SHADER, {"u_texture": present, "u_gain": gain})
        finally:
            if previous is not None:
                previous.use()
        return self._target.texture
