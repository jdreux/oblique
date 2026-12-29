"""Blackout, freeze and panic: socket methods, actions, keys of the output window and status."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oblique.control.actions import register_action, run_action
from oblique.control.server import number
from oblique.core import window_keys
from oblique.core.errors import ObliqueError
from oblique.core.output_stage import BLACKOUT_FADE_S

if TYPE_CHECKING:
    from oblique.control.show import Show


def install(show: Show) -> None:
    stage = show.runner.stage
    stage.prepare(show.runner.present)

    def report() -> None:
        show.server.set_status("blackout", stage.blacked_out)
        show.server.set_status("frozen", stage.frozen)

    def switch(on: bool | None, now: bool) -> bool:
        if on is None:
            return not now
        if not isinstance(on, bool):
            raise ObliqueError("USAGE_ERROR", f"on must be true or false, got {on!r}.")
        return on

    def blackout(on: bool | None = None, fade_s: float = BLACKOUT_FADE_S) -> dict[str, bool]:
        stage.blackout(switch(on, stage.blacked_out), number("fade_s", fade_s, minimum=0.0))
        report()
        return {"blackout": stage.blacked_out}

    def freeze(on: bool | None = None) -> dict[str, bool]:
        stage.frozen = switch(on, stage.frozen)
        report()
        return {"frozen": stage.frozen}

    def panic() -> dict[str, bool]:
        try:
            show.runner.panic()
        finally:  # the picture is black even if going to the initial scene failed
            report()
        return {"blackout": stage.blacked_out, "frozen": stage.frozen}

    for name, handler in (("blackout", blackout), ("freeze", freeze), ("panic", panic)):
        show.server.register(name, handler)
        register_action(name, handler)
    window = getattr(show.engine, "window", None)  # a headless show has none
    if window is not None:
        window_keys.listen(window, run_action)
    report()
