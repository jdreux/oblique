"""What ``oblique start`` and ``oblique live`` share: a patch that runs, and the work around its frames."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from oblique.control.features import install_all
from oblique.control.ramps import FrameTime
from oblique.control.server import ControlServer
from oblique.core import live_api, patch_loader
from oblique.core.live_helpers import make_controls_fn, make_midi_learn_fn, make_midi_map_fn, make_slider_fn
from oblique.core.logger import error, info, warning
from oblique.core.midi_mapper import MidiMapper
from oblique.core.param_store import ParamStore, set_active_store
from oblique.core.presets import load_preset, unknown_keys_warning
from oblique.core.reload import Reloader, default_roots
from oblique.core.scenes import load_scene_preset
from oblique.inputs.audio import devices

if TYPE_CHECKING:
    from oblique.core.oblique_engine import ObliqueEngine
    from oblique.core.patch_loader import LoadedPatch
    from oblique.core.runner import FrameRunner, StepResult

_CHART_SECONDS = 0.05  # between two points of one chart


class Show:
    """
    A patch with its values, its reloader and its control server::

        with Show("projects.umbra.patch") as show:
            loaded = show.load((1920, 1080))
            show.run(ObliqueEngine(loaded.patch, 1920, 1080))

    Before each frame it answers the control socket, then brings the patch up to date with its files,
    then calls the hooks given to :meth:`on_frame`. The features in :mod:`oblique.control.features`
    add those.

    ``store`` and ``midi`` are there from the start. ``engine``, ``runner``, ``reloader`` and
    ``server`` are there once the engine has opened its window: in features, hooks and handlers.
    With *control* false ``server`` has no socket, and is otherwise the same. *midi* says which MIDI
    inputs are opened: ``all``, ``none`` or part of a name. A sound device that is not there is waited
    for, silently, unless *audio_required*. *agent* says that the artist lets an agent change the show.
    *light_path* opens the page of ``oblique path`` with it.
    """

    def __init__(
        self,
        patch: str,
        *,
        control: bool = True,
        midi: str = "none",
        audio_required: bool = False,
        agent: bool = False,
        light_path: bool = False,
    ) -> None:
        self.patch = patch
        self.control = control
        self.midi_wanted = midi  # the inputs to open: all, none or part of a name
        self.audio_required = audio_required
        self.agent = agent  # the artist lets an agent change the show
        self.light_path = light_path  # open its page with the show
        self._missing_ok_before = False
        self.store = ParamStore()
        # For the output stage; no module owns it, so it stays through reloads.
        self.store.register("level", group="master", default=1.0, min=0.0, max=1.0, description="Output level")
        self.midi = MidiMapper(self.store)
        self.loaded: LoadedPatch | None = None
        self.engine: ObliqueEngine | None = None
        self.reloader: Reloader | None = None
        self.server: ControlServer | None = None
        self._hooks: list[Callable[[float], None]] = []
        self._failing: set[int] = set()  # hooks, by position
        self._closing: list[Callable[[], None]] = []
        self._charted: dict[str, float] = {}
        self._frame_time: FrameTime | None = None
        self._store_before: ParamStore | None = None

    @property
    def runner(self) -> FrameRunner:
        return self.engine.runner

    def __enter__(self) -> Show:
        self._store_before = set_active_store(self.store)
        self._missing_ok_before = devices.set_missing_ok(not self.audio_required)
        self._wire()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # -- For features ---------------------------------------------------------

    def on_frame(self, hook: Callable[[float], None]) -> None:
        """Call *hook* before every frame with the seconds between the last two frames, 0 before the second.

        That is the time the patch sees (``frame.dt``), at most 0.1. An exception is logged and does not
        stop the show.
        """
        self._hooks.append(hook)

    def on_close(self, callback: Callable[[], None]) -> None:
        """Call *callback* when the show ends. The runner and its GL context are gone by then."""
        self._closing.append(callback)

    def quit(self) -> None:
        """End the show before the next frame."""
        self.engine.stop()

    # -- For start and live ---------------------------------------------------

    def load(
        self, size: tuple[int, int], values: Mapping[str, float] | None = None, preset: str | None = None
    ) -> LoadedPatch:
        """Build the patch at *size* in pixels, load *preset* if one is named, and set *values* over it.

        The preset of the initial scene, if the patch has scenes, comes before both.
        """
        with self.store.rebuild():
            self.loaded = patch_loader.load_patch(self.patch, *size)
        if getattr(self.loaded.patch, "scenes", None):
            load_scene_preset(self.loaded.patch, self.loaded.patch.initial, self.store)
        if preset is not None:
            done = load_preset(self.loaded.file, preset, self.store)
            if done.unknown:
                warning(unknown_keys_warning(done).message)
        self.store.apply(values or {})
        return self.loaded

    def run(
        self,
        engine: ObliqueEngine,
        *,
        python: bool = False,
        shaders: bool = False,
        sound: bool = True,
        after_frame: Callable[[StepResult], None] | None = None,
    ) -> None:
        """Run *engine* with the loaded patch until it stops.

        *python* and *shaders* say which files are watched. A ``reload`` that a client asks for loads
        both. The rest is as for :class:`~oblique.core.reload.Reloader` and ``ObliqueEngine.run``.
        """
        self.engine = engine
        engine.on_status = self._display_status
        engine.audio_required = self.audio_required

        def before_frame() -> None:
            if self.server is None:  # the runner is there once the engine runs
                self._open(python, shaders, sound)
            self._before_frame()

        engine.run(before_frame, after_frame)

    def _display_status(self, status: Mapping[str, Any]) -> None:
        if self.server is not None:
            self.server.set_status("display", dict(status))

    def close(self) -> None:
        """Undo everything. Called at the end of the ``with`` block."""
        steps = [*reversed(self._closing), *(part.close for part in (self.reloader, self.server) if part is not None)]
        self._closing, self.reloader, self.server = [], None, None
        for step in steps:
            try:
                step()
            except Exception as exc:
                error(f"Closing the show: {type(exc).__name__}: {exc}")
        live_api._unwire()
        devices.set_missing_ok(self._missing_ok_before)
        set_active_store(self._store_before)

    # -- Around each frame ----------------------------------------------------

    def _open(self, python: bool, shaders: bool, sound: bool) -> None:
        interval = 0.25 if python or shaders else None  # without a thread when there is nothing to watch
        self.reloader = Reloader(
            self.runner,
            self.loaded,
            default_roots(self.loaded),
            python=python,
            shaders=shaders,
            sound=sound,
            interval=interval,
        )
        options = {"patch": self.patch, "quit": self.quit, "agent": self.agent}
        try:
            server = ControlServer(self.runner, self.store, self.reloader, listen=self.control, **options)
        except OSError as exc:
            warning(f"No control socket for this show: {exc}")
            server = ControlServer(self.runner, self.store, self.reloader, listen=False, **options)
        else:
            if self.control:
                info("Control socket open: 'oblique ctl hello'")
        self.server = server
        self._frame_time = FrameTime(self.runner)
        install_all(self)
        if devices.any_lost():  # said again, as the panel was not there when it happened
            warning("A sound device is missing. The show runs without it and keeps looking for it.")

    def _before_frame(self) -> None:
        self.server.pump()
        self.reloader.poll()
        dt = self._frame_time.passed()
        for position, hook in enumerate(tuple(self._hooks)):
            try:
                hook(dt)
            except Exception as exc:
                if position not in self._failing:  # once, until it works again
                    self._failing.add(position)
                    name = getattr(hook, "__qualname__", repr(hook))
                    error(f"Before the frame, {name} failed: {type(exc).__name__}: {exc}")
            else:
                self._failing.discard(position)

    # -- What patches import from oblique.core.live_api -----------------------

    def _wire(self) -> None:
        live_api._wire(
            self.store,
            make_controls_fn(self.store, None),
            make_slider_fn(self.store, None),
            make_midi_learn_fn(self.midi),
            make_midi_map_fn(self.midi),
            chart_fn=self._chart,
        )

    def _chart(self, channel: str, value: float) -> None:
        now = time.monotonic()
        if self.server is None or now - self._charted.get(channel, 0.0) < _CHART_SECONDS:
            return
        self._charted[channel] = now
        self.server.publish("chart", {"channel": channel, "value": value})
