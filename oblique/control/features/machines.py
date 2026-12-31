"""The Elektron machines that the patch listens to: ``machine.list`` and the ``machines`` entry of the status."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from oblique.inputs.device.elektron.machine_input import ElektronInput

if TYPE_CHECKING:
    from oblique.control.show import Show


def install(show: Show) -> None:
    listening: list[ElektronInput] = []

    def boxes() -> list[ElektronInput]:
        return [item for item in show.reloader.patch.inputs if isinstance(item, ElektronInput)]

    def list_machines() -> list[dict[str, Any]]:
        return [box.describe() for box in boxes()]

    def report(dt: float = 0.0) -> None:
        listening[:] = boxes()
        found = [{"machine": box.machine and box.machine.name, "state": box.state} for box in listening]
        show.server.set_status("machines", found)

    def stop() -> None:
        """The engine stops only the input that is the patch's ``audio_output``."""
        for box in listening:
            if box.is_started:
                box.stop()

    show.server.register("machine.list", list_machines)
    show.on_frame(report)
    show.on_close(stop)
