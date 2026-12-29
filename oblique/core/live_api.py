"""Public API for live-coding patches.

Import these in your patch files instead of relying on builtins::

    from oblique.core.live_api import controls, slider, store, midi_learn, midi_map

The functions are no-ops until ``oblique start`` or ``live`` wires them up, so patches
can still be loaded by ``oblique render`` or tests without crashing.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from typing import TYPE_CHECKING, Callable, Optional

from oblique.core.param_store import ParamStore, active_store

if TYPE_CHECKING:
    from oblique.modules.core.base_av_module import BaseAVModule

# -- Module-level state, wired by oblique/control/show.py at startup ---------

_controls_fn: Optional[callable] = None
_slider_fn: Optional[callable] = None
_midi_learn_fn: Optional[callable] = None
_midi_map_fn: Optional[callable] = None
_chart_fn: Optional[callable] = None


class _StoreProxy:
    """Proxy so ``from core.live_api import store`` delegates to the real ParamStore."""

    _store: Optional[ParamStore] = None

    def __getattr__(self, name: str):
        if self._store is None:
            raise RuntimeError("store is not available outside of `oblique start` and `oblique live`")
        return getattr(self._store, name)


store: ParamStore = _StoreProxy()  # type: ignore[assignment]


def _wire(
    real_store: ParamStore,
    controls_fn: callable,
    slider_fn: callable,
    midi_learn_fn: callable,
    midi_map_fn: callable,
    chart_fn: Optional[callable] = None,
) -> None:
    """Called by a show to install the real implementations."""
    global _controls_fn, _slider_fn, _midi_learn_fn, _midi_map_fn, _chart_fn
    store._store = real_store  # type: ignore[attr-defined]
    _controls_fn = controls_fn
    _slider_fn = slider_fn
    _midi_learn_fn = midi_learn_fn
    _midi_map_fn = midi_map_fn
    _chart_fn = chart_fn


def _unwire() -> None:
    """Make the functions no-ops again."""
    global _controls_fn, _slider_fn, _midi_learn_fn, _midi_map_fn, _chart_fn
    store._store = None  # type: ignore[attr-defined]
    _controls_fn = _slider_fn = _midi_learn_fn = _midi_map_fn = _chart_fn = None


_held: Optional[list[Callable[[], None]]] = None


@contextmanager
def hold() -> Iterator[list[Callable[[], None]]]:
    """Hold back what a patch asks of the panel, the MIDI mapper and the log, for a patch that may yet fail.

    Yields the calls, to be made once the patch is shown or else dropped. The store of values changes
    at once. Points sent to a chart are lost, and the panel is not told about new sliders.
    """
    global _held
    previous, _held = _held, []
    try:
        yield _held
    finally:
        _held = previous


def _now_or_held(call: Callable[[], None]) -> None:
    if _held is None:
        call()
    else:
        _held.append(call)


# -- Public API ---------------------------------------------------------------


def controls(*modules: "BaseAVModule", group: Optional[str] = None) -> None:
    """Show the values of modules as sliders in the control panel, under *group* or each module's name.

    Every value can be set without this too. The modules are not changed: a value that follows the
    music keeps doing so, and its slider scales it.
    """
    if _controls_fn is not None and _held is None:
        _controls_fn(*modules, group=group)
        return
    store = active_store()
    if store is not None:
        from oblique.core.live_helpers import show_controls

        show_controls(store, *modules, group=group)


def slider(
    name: str,
    min: float = 0.0,
    max: float = 1.0,
    default: float = 0.5,
    group: str = "custom",
) -> Optional[ParamStore]:
    """Create a standalone slider parameter."""
    if _slider_fn is None:
        return None
    if _held is not None:
        store.register(name, min=min, max=max, default=default, group=group)
        return store
    return _slider_fn(name, min=min, max=max, default=default, group=group)


def midi_learn(param_key: str) -> None:
    """Enter MIDI learn mode for a parameter."""
    if _midi_learn_fn is not None:
        _now_or_held(partial(_midi_learn_fn, param_key))


def midi_map(cc: int, param_key: str) -> None:
    """Map a MIDI CC number to a parameter."""
    if _midi_map_fn is not None:
        _now_or_held(partial(_midi_map_fn, cc, param_key))


def chart(channel: str, value: float) -> None:
    """Send a data point to a named sparkline chart in the TUI, and to clients of the control socket.

    Call this every frame from your tick callback to visualize a value
    over time without flooding the log panel::

        chart("amplitude", amplitude)
    """
    if _chart_fn is not None and _held is None:
        _chart_fn(channel, value)


def log(*args: object) -> None:
    """Print to the TUI log panel. Drop-in replacement for ``print()``."""
    from oblique.core.logger import info

    _now_or_held(partial(info, " ".join(str(a) for a in args)))
