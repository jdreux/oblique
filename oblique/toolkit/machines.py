"""The tool that lists the Elektron machines, with the names of their channels."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oblique.toolkit.registry import tool
from oblique.toolkit.results import Result


@dataclass
class MachineList(Result):
    machines: list[dict[str, Any]]  # name, label, device, tested and channels (name, label, kind, inputs) of each

    def summary(self) -> str:
        blocks = []
        for machine in self.machines:
            plugged = f" - plugged in as '{machine['device']}'" if machine["device"] else ""
            untested = "" if machine["tested"] else " (channels from Elektron's manual, not tried on a machine)"
            names = ", ".join(channel["name"] for channel in machine["channels"])
            blocks.append(f"{machine['name']}: {machine['label']}{plugged}{untested}\n  {names}")
        return "\n".join(blocks)


@tool("list_machines", "List the Elektron machines and the names of their channels.", cli="list-machines")
def list_machines(*, machine: str | None = None) -> MachineList:
    """List what elektron("<machine>") gives a patch: the channels by name, and whether it is plugged in.

    Args:
        machine: Only this machine, for example tonverk or digitakt 2.
    """
    from oblique.inputs.audio.core.audio_device_input import iter_audio_devices
    from oblique.inputs.audio.sources import AudioDeviceError
    from oblique.inputs.device.elektron.machines import MACHINES, get_machine, identify

    plugged: dict[str, str] = {}
    try:
        for device in iter_audio_devices():
            found = identify(device.name)
            if found is not None:
                plugged.setdefault(found.name, device.name)
    except AudioDeviceError:
        pass  # without a sound system nothing is plugged in
    return MachineList(
        [
            {
                "name": entry.name,
                "label": entry.label,
                "device": plugged.get(entry.name),
                "tested": entry.tested,
                "channels": [
                    {"name": c.name, "label": c.label, "kind": c.kind, "inputs": [index + 1 for index in c.inputs]}
                    for c in entry.channels
                ],
            }
            for entry in (MACHINES if machine is None else (get_machine(machine),))
        ]
    )
