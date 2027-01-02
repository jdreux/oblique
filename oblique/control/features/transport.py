"""Stopping and going on, moving in the track, and going round a passage: ``pause``, ``seek`` and ``loop.*``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oblique.control.actions import register_action
from oblique.control.server import number, switch
from oblique.core import playback
from oblique.core.errors import ObliqueError

if TYPE_CHECKING:
    from oblique.control.show import Show
    from oblique.core.reload import ReloadEvent

SHORTEST_LOOP = 0.5  # seconds


def install(show: Show) -> None:  # noqa: C901
    runner = show.runner
    loop: list[tuple[float, float]] = []  # none or one

    def hears_a_device() -> bool:
        return runner.source is not None and runner.source.is_live

    def pause(on: bool | None = None) -> dict[str, bool]:
        on = switch(on, runner.hold is not None)
        (playback.hold if on else playback.go_on)(runner)
        show.server.set_status("paused", on)
        return {"paused": on}

    def redraw(event: ReloadEvent) -> None:
        if event.kind == "reload_ok":  # of a shader, say
            runner.redraw()

    def report() -> None:
        show.server.set_status("loop", {"start": loop[0][0], "end": loop[0][1]} if loop else None)

    def seek(t: float) -> dict[str, float]:
        t = number("t", t, minimum=0.0)
        playback.seek(runner, t)
        return {"t": t}

    def set_loop(start: float, end: float) -> dict[str, float]:
        start, end = number("start", start, minimum=0.0), number("end", end)
        if end - start < SHORTEST_LOOP:
            raise ObliqueError("USAGE_ERROR", f"A loop lasts at least {SHORTEST_LOOP:g} s, got {start:g} to {end:g}.")
        now = runner.last.frame.t if runner.last is not None else 0.0
        if hears_a_device() or not start <= now < end:
            seek(start)  # before anything is kept, as it raises for a device
        loop[:] = [(start, end)]
        report()
        return {"start": start, "end": end}

    def clear() -> None:
        loop.clear()
        report()

    def go_round(dt: float) -> None:
        if loop and runner.last is not None and runner.last.frame.t >= loop[0][1]:
            if hears_a_device():  # since a reload
                clear()
            else:
                seek(loop[0][0])

    show.server.register("pause", pause)
    show.server.register("seek", seek)
    show.server.register("loop.set", set_loop)
    show.server.register("loop.clear", clear)
    register_action("pause", pause)
    register_action("seek", seek)
    show.on_close(show.store.watch(lambda key, value: runner.redraw()))
    show.reloader.listeners.append(redraw)
    show.server.set_status("paused", False)
    show.on_frame(go_round)
    report()
