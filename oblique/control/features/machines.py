"""The Elektron machines that are plugged in, and those that the patch hears: ``machine.list`` and ``machine.use``.

A thread looks once a second at what is plugged in, for the ``plugged_in`` entry of the status. ``machine.use``
puts a machine in the place of every sound input of the patch, as ``--audio`` does for a whole run, and builds
the patch again with it. The patch's files stay as they are, and the next show starts with their own sound.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from oblique.core.errors import ObliqueError
from oblique.core.logger import info, warning
from oblique.inputs.audio.attached import attached_inputs
from oblique.inputs.audio.core.source_audio_input import SourceAudioInput
from oblique.inputs.audio.sources import active_override, replacing_override
from oblique.inputs.device.elektron.machine_input import ElektronInput, heard_machines
from oblique.inputs.device.elektron.machines import Machine, get_machine, identify

if TYPE_CHECKING:
    from oblique.control.show import Show

LOOK_S = 1.0  # between two looks at what is plugged in


def install(show: Show) -> None:
    _Machines(show)


class _Machines:
    def __init__(self, show: Show) -> None:
        self._show, self._server = show, show.server
        self._own_sound = active_override()  # None, or what --audio says
        self._used: Machine | None = None
        self._listening: list[ElektronInput] = []
        self._over = threading.Event()
        self._server.register("machine.list", self.describe)
        self._server.register("machine.use", self.use)
        self._plugged: list[dict[str, Any]] = []
        self._tell()
        show.on_frame(self._report)
        show.on_close(self._stop)
        threading.Thread(target=self._watch, name="machine-watch", daemon=True).start()

    def describe(self) -> list[dict[str, Any]]:
        return [heard.describe() for heard in heard_machines(self._show.reloader.patch.inputs)]

    # -- Which one is heard ----------------------------------------------------

    def use(self, name: str | None = None) -> dict[str, Any]:
        """Hear the machine *name* in place of the patch's own sound, or without one that sound again."""
        if name is not None and not isinstance(name, str):
            raise ObliqueError("USAGE_ERROR", "name must be the name of a machine, or null.")
        machine = None if name is None else get_machine(name)
        reloader = self._show.reloader
        if machine is not self._used:
            sound = self._own_sound if machine is None else f"device:{machine.name}"
            with replacing_override(sound):
                if machine is not None and not any(
                    isinstance(item, SourceAudioInput) for item in reloader.patch.inputs
                ):
                    message = "This patch listens to no sound, so a machine would change nothing."
                    raise ObliqueError("USAGE_ERROR", message, "Give it a sound input, such as elektron().")
                reloader.edit(reloader.edits)
            self._used = machine
            self._tell()
        return {"machine": machine and machine.name}

    def _report(self, dt: float = 0.0) -> None:
        inputs = self._show.reloader.patch.inputs
        self._listening = [item for item in inputs if isinstance(item, ElektronInput)]
        heard = [{"machine": one.machine and one.machine.name, "state": one.state} for one in heard_machines(inputs)]
        self._server.set_status("machines", heard)

    # -- What is plugged in ----------------------------------------------------

    def _watch(self) -> None:
        known: dict[str, dict[str, Any]] = {}
        while True:
            try:
                found = _plugged_in()
            except Exception as exc:  # said once, as the next look fails likewise
                warning(f"Looking for Elektron machines failed: {type(exc).__name__}: {exc}")
                return
            if self._over.is_set():
                return
            for name in found.keys() - known.keys():
                info(
                    f"{found[name]['label']} is plugged in. 'oblique ctl machine.use name=\"{name}\"' takes its sound."
                )
            known = found
            self._plugged = list(found.values())
            self._tell()
            if self._over.wait(LOOK_S):
                return

    def _tell(self) -> None:
        about = {"machines": self._plugged, "used": self._used and self._used.name}
        self._server.set_status("plugged_in", about)

    def _stop(self) -> None:
        self._over.set()
        with replacing_override(self._own_sound):
            pass
        for box in self._listening:  # the engine stops only the input that is the patch's audio_output
            if box.is_started:
                box.stop()


def _plugged_in() -> dict[str, dict[str, Any]]:
    """The machines that send sound to this computer now, by name."""
    found: dict[str, dict[str, Any]] = {}
    for device in attached_inputs():
        machine = identify(device.name)
        if machine is not None and machine.name not in found:
            about = {"name": machine.name, "label": machine.label, "device": device.name}
            found[machine.name] = {**about, "inputs": device.inputs, "of": machine.inputs, "tested": machine.tested}
    return found
