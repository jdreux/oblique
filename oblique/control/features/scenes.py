"""Scenes: ``scene.list``, ``scene.go``, its action and the ``scene`` entry of the status."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from oblique.control.actions import register_action
from oblique.core.scenes import pattern_name

if TYPE_CHECKING:
    from oblique.control.show import Show


def install(show: Show) -> None:
    runner = show.runner
    runner.scene_ramps = show.server.ramps  # one set of ramps, so that the latest morph of a value wins

    def report(dt: float = 0.0) -> None:
        state = runner.scenes
        status = None
        if runner.patch.scenes:
            status = {"name": state.target, "fading_from": state.previous}
        show.server.set_status("scene", status)

    def list_scenes() -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "preset": scene.preset,
                "fade_s": scene.fade_s,
                "patterns": [pattern_name(program) for program in scene.programs],
                "current": name == runner.scene,
            }
            for name, scene in (runner.patch.scenes or {}).items()
        ]

    def go(name: str, fade_s: float | None = None, curve: str = "smooth") -> dict[str, str]:
        runner.go(name, fade_s, curve)
        report()
        return {"name": name}

    show.server.register("scene.list", list_scenes)
    show.server.register("scene.go", go)
    register_action("scene.go", go)
    show.on_frame(report)
    runner.prewarm()
    report()
