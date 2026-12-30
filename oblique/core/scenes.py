"""Scenes: the several looks of one patch, and the fade from one to another.

A patch gives :class:`Scene` objects in place of a tick callback. The frame loop keeps which one is
shown in a :class:`SceneState`; ask it to change with ``runner.go`` or, from patch code, :func:`go`.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from oblique.core.errors import ObliqueError
from oblique.core.logger import warning
from oblique.core.presets import load_preset, read_preset, unknown_keys_warning

if TYPE_CHECKING:
    from oblique.control.ramps import Ramps
    from oblique.core.oblique_patch import ObliquePatch
    from oblique.core.param_store import ParamStore
    from oblique.core.runner import FrameRunner
    from oblique.modules.core.base_av_module import BaseAVModule

_PATTERN = re.compile(r"([A-H])(0?[1-9]|1[0-6])", re.IGNORECASE)
CURVES = ("linear", "smooth")
DEFAULT_FADE_S = 1.0
RELEASE_AFTER_S = 30.0  # of patch time, after which a scene that was left gives up its trails


def program_of(pattern: str | int) -> int:
    """The MIDI program change, 0 to 127, that an Elektron machine sends for *pattern*: ``A01`` to ``H16``.

    A number is taken as the program itself.
    """
    if isinstance(pattern, int) and not isinstance(pattern, bool) and 0 <= pattern <= 127:
        return pattern
    found = _PATTERN.fullmatch(pattern) if isinstance(pattern, str) else None
    if found is None:
        raise ValueError(f"A pattern is 'A01' to 'H16', or a program number from 0 to 127, got {pattern!r}.")
    return (ord(found[1].upper()) - ord("A")) * 16 + int(found[2]) - 1


def pattern_name(program: int) -> str:
    """``A01`` for program 0, up to ``H16`` for 127."""
    return f"{chr(ord('A') + program // 16)}{program % 16 + 1:02d}"


@dataclass
class Scene:
    """
    One look of a patch.

    Parameters
    ----------
    module:
        What is drawn.
    preset:
        A preset of the patch, loaded on entering the scene and morphed over the fade.
    fade_s:
        Seconds of the fade into this scene when none are given; ``None`` for 1.
    pattern:
        The pattern of an Elektron machine that brings up this scene in a show, such as ``"A02"``, or a
        list of them. A number from 0 to 127 is a MIDI program change from any other gear.
    """

    module: BaseAVModule
    preset: str | None = None
    fade_s: float | None = None
    pattern: str | int | Sequence[str | int] | None = None

    def __post_init__(self) -> None:
        _ = self.programs  # raises for a pattern that there is not

    @property
    def programs(self) -> tuple[int, ...]:
        """The MIDI program changes that bring up this scene."""
        if self.pattern is None:
            return ()
        patterns = (self.pattern,) if isinstance(self.pattern, (str, int)) else self.pattern
        return tuple(program_of(pattern) for pattern in patterns)


def find_scene(patch: ObliquePatch, name: str) -> Scene:
    """The scene *name*. Raises :class:`~oblique.core.errors.ObliqueError` with ``SCENE_NOT_FOUND``."""
    scenes = patch.scenes
    if not scenes:
        hint = "Give ObliquePatch a 'scenes' dict in place of its tick callback."
        raise ObliqueError("SCENE_NOT_FOUND", "This patch has no scenes.", hint)
    if not isinstance(name, str) or name not in scenes:
        listed = ", ".join(scenes)
        message = f"No scene is called '{name}'. The scenes are: {listed}."
        raise ObliqueError("SCENE_NOT_FOUND", message, f"Use one of: {listed}.", details={"scenes": list(scenes)})
    return scenes[name]


def load_scene_preset(
    patch: ObliquePatch, name: str, store: ParamStore, ramps: Ramps | None = None, morph_s: float = 0.0
) -> None:
    """Load the preset of the scene *name* into *store*, if it has one."""
    preset = find_scene(patch, name).preset
    if preset is None:
        return
    done = load_preset(_patch_file(patch, preset), preset, store, ramps=ramps, morph_s=morph_s)
    if done.unknown:
        warning(unknown_keys_warning(done).message)


def check_scene_preset(patch: ObliquePatch, name: str) -> None:
    """Raise if the preset of the scene *name* cannot be read."""
    preset = find_scene(patch, name).preset
    if preset is not None:
        read_preset(_patch_file(patch, preset), preset)


def _patch_file(patch: ObliquePatch, preset: str):
    if patch.file is None:
        message = f"The preset '{preset}' cannot be found, as this patch was not loaded from a file."
        raise ObliqueError("PRESET_NOT_FOUND", message)
    return patch.file


class SceneState:
    """
    Which scene is shown, and how far a fade has got. It holds names only, so that a patch can be
    replaced under it. Times are seconds of patch time, as :meth:`advance` is told of them.

    ``current`` is the scene shown or faded to. During a fade ``previous`` is the scene faded from,
    or ``still`` is true: the fade starts from the picture as it was.
    """

    def __init__(self) -> None:
        self.home: str | None = None  # where a new run starts; None for the patch's initial scene
        self.current: str | None = None
        self._pending: tuple[str, float, str] | None = None
        self._releases: list[tuple[float, int]] = []  # when, and the first frame of those that keep theirs
        self._time = 0.0
        self.cancel_fade()

    def copy(self) -> SceneState:
        """This state as it is now, which goes on by itself."""
        twin = copy.copy(self)
        twin._releases = list(self._releases)
        return twin

    def cancel_fade(self) -> None:
        self.previous: str | None = None
        self.still = False
        self._elapsed = 0.0
        self._duration = 0.0
        self._curve = "smooth"

    @property
    def target(self) -> str | None:
        """The scene that is shown, or on its way."""
        return self._pending[0] if self._pending else self.current

    @property
    def fading(self) -> bool:
        return self.still or self.previous is not None

    @property
    def mix(self) -> float:
        """The share of ``current`` in the picture, 1 outside a fade."""
        if not self.fading:
            return 1.0
        share = min(1.0, max(0.0, self._elapsed / self._duration))
        return share if self._curve == "linear" else share * share * (3.0 - 2.0 * share)

    def reset(self, patch: ObliquePatch, name: str | None = None) -> None:
        """Show *name* (default: ``home``, else the initial scene) at once, with nothing under way."""
        self.cancel_fade()
        self._pending = None
        self._releases = []
        self.current = None
        if patch.scenes:
            wanted = name or self.home
            self.current = wanted if wanted in patch.scenes else patch.initial

    def adopt(self, patch: ObliquePatch, next_frame: int) -> None:
        """Go on with another patch, keeping the scene and a fade by name where it has them."""
        scenes = patch.scenes or {}
        if self._pending and self._pending[0] not in scenes:
            self._pending = None
        if self.current not in scenes:
            if self.current is not None and scenes:
                warning(f"The patch has no scene '{self.current}' any more; showing '{patch.initial}'.")
            self.reset(patch)
        elif self.previous is not None and self.previous not in scenes:
            self.cancel_fade()
        # Scenes that are not on screen give up what was carried over to them, in due course.
        self._releases = [(self._time + RELEASE_AFTER_S, next_frame)] if scenes else []

    def request(self, patch: ObliquePatch, name: str, fade_s: float | None = None, curve: str = "smooth") -> None:
        """Fade to *name* from the next :meth:`advance` on. Asking for the scene on its way does nothing.

        Raises :class:`~oblique.core.errors.ObliqueError` for an unknown scene, a preset that cannot
        be read or a fade that is no time or curve.
        """
        scene = find_scene(patch, name)
        if fade_s is None:
            fade_s = scene.fade_s if scene.fade_s is not None else DEFAULT_FADE_S
        if isinstance(fade_s, bool) or not isinstance(fade_s, (int, float)) or not 0 <= fade_s < math.inf:
            raise ObliqueError("USAGE_ERROR", f"fade_s must be a number of seconds from 0, got {fade_s!r}.")
        if curve not in CURVES:
            raise ObliqueError("USAGE_ERROR", f"curve must be one of {', '.join(CURVES)}, got {curve!r}.")
        if name == self.target:
            return
        check_scene_preset(patch, name)
        self._pending = (name, float(fade_s), curve)

    def advance(self, dt: float, next_frame: int) -> tuple[str, float, bool] | None:
        """Let *dt* seconds pass before the frame *next_frame* is drawn.

        Returns the scene that is entered now, with the seconds of its fade and whether it starts
        from the picture as it is, which the caller then has to keep.
        """
        self._time += dt
        if self.fading:
            self._elapsed += dt
        entered = None
        pending, self._pending = self._pending, None
        if pending is not None and pending[0] != self.current:
            name, seconds, curve = pending
            if name == self.previous:  # turn back from where the fade is
                left = 1.0 - min(1.0, self._elapsed / self._duration)
                self.previous, self._elapsed, hold = self.current, seconds * left, False
            elif self.fading:  # a third scene: two are never exceeded, so the mix is held still
                self.previous, self.still, self._elapsed, hold = None, True, 0.0, True
            else:
                self.previous, self._elapsed, hold = self.current, 0.0, False
            self.current, self._duration, self._curve = name, seconds, curve
            entered = (name, seconds, hold)
        if self.fading and self._elapsed >= self._duration - 1e-9:
            self.cancel_fade()
            self._releases.append((self._time + RELEASE_AFTER_S, next_frame))
        return entered

    def due(self) -> int | None:
        """A frame number once a release is due: what has not been drawn since may go."""
        frame = None
        while self._releases and self._releases[0][0] <= self._time + 1e-9:
            frame = self._releases.pop(0)[1]
        return frame


_running: FrameRunner | None = None


@contextmanager
def running(runner: FrameRunner | None) -> Iterator[None]:
    """Make :func:`go` steer *runner* inside this block, or do nothing for ``None``."""
    global _running
    previous, _running = _running, runner
    try:
        yield
    finally:
        _running = previous


def go(name: str, fade_s: float | None = None, curve: str = "smooth") -> None:
    """Fade to the scene *name*, from patch code: ``oblique.go("drop")``.

    It takes effect with the next frame, and does nothing while that scene is already shown or on its
    way, so it may be called in every frame. Outside a running frame loop it does nothing. *fade_s*
    defaults to the scene's own, else 1; *curve* is ``smooth`` or ``linear``.
    """
    if _running is not None:
        _running.go(name, fade_s, curve)
