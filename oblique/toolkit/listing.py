"""Commands that are not tools: what this machine and this installation have."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.toolkit.registry import all_tools, command
from oblique.toolkit.results import Result


def table(headers: tuple[str, ...], rows: list[tuple[Any, ...]], right: tuple[int, ...]) -> str:
    texts = [headers, *(tuple(str(cell) for cell in row) for row in rows)]
    widths = [max(len(row[column]) for row in texts) for column in range(len(headers))]
    lines = [
        "  ".join(cell.rjust(width) if i in right else cell.ljust(width) for i, (cell, width) in enumerate(cells))
        for cells in (list(zip(row, widths)) for row in texts)
    ]
    return "\n".join([lines[0].rstrip(), "-" * len(lines[0]), *(line.rstrip() for line in lines[1:])])


@dataclass
class ToolList(Result):
    tools: list[dict[str, Any]]  # name, summary and params_schema of each

    def summary(self) -> str:
        width = max(len(entry["name"]) for entry in self.tools)
        return "\n".join(f"{entry['name']:<{width}}  {entry['summary']}" for entry in self.tools)


@command("tools", "List the tools, with the JSON Schema of their parameters under --json.")
def tools() -> ToolList:
    """List every tool of the toolkit."""
    return ToolList(
        [{"name": spec.name, "summary": spec.summary, "params_schema": spec.params_schema} for spec in all_tools()]
    )


@dataclass
class MonitorList(Result):
    monitors: list[dict[str, Any]]

    def summary(self) -> str:
        if not self.monitors:
            return "No monitors found."
        rows = [
            (
                entry["id"],
                entry["name"],
                f"{entry['width']}x{entry['height']}" if entry["width"] else "?",
                entry["refresh_rate"] or "?",
                "yes" if entry["primary"] else "",
            )
            for entry in self.monitors
        ]
        return table(("ID", "Name", "Resolution", "Hz", "Primary"), rows, right=(2, 3))


@command("list-monitors", "List available display monitors.")
def list_monitors() -> MonitorList:
    """List the monitors a window can open on."""
    import glfw

    if not glfw.init():
        raise ObliqueError("GL_CONTEXT_UNAVAILABLE", "failed to initialize GLFW", "A display is needed.")
    try:
        primary = glfw.get_primary_monitor()
        found = []
        for index, monitor in enumerate(glfw.get_monitors() or []):
            name = glfw.get_monitor_name(monitor) or "Unknown"
            mode = glfw.get_video_mode(monitor)
            found.append(
                {
                    "id": index,
                    "name": name.decode() if isinstance(name, bytes) else name,
                    "width": mode.size[0] if mode else None,
                    "height": mode.size[1] if mode else None,
                    "refresh_rate": mode.refresh_rate if mode else None,
                    "primary": monitor == primary,
                }
            )
        return MonitorList(found)
    finally:
        glfw.terminate()


@dataclass
class DeviceList(Result):
    audio: list[dict[str, Any]]
    midi: list[dict[str, Any]]

    def summary(self) -> str:
        parts = ["No audio devices found.", "No MIDI devices found."]
        if self.audio:
            rows = [
                (entry["id"], entry["name"], entry["inputs"], entry["outputs"], entry["machine"] or "")
                for entry in self.audio
            ]
            parts[0] = "Audio devices\n" + table(("ID", "Name", "In", "Out", "Elektron machine"), rows, right=(2, 3))
        if self.midi:
            rows = [
                (entry["name"], "yes" if entry["input"] else "-", "yes" if entry["output"] else "-")
                for entry in self.midi
            ]
            parts[1] = "MIDI devices\n" + table(("Name", "In", "Out"), rows, right=(1, 2))
        return "\n\n".join(parts)


@command("list-devices", "List available audio and MIDI devices.")
def list_devices() -> DeviceList:
    """List the audio and MIDI devices a patch can open."""
    import sounddevice

    from oblique.inputs.device.elektron.machines import identify

    try:
        devices = list(sounddevice.query_devices())
    except Exception as exc:
        raise ObliqueError("AUDIO_DEVICE_NOT_FOUND", f"unable to enumerate audio devices: {exc}") from exc
    audio = [
        {
            "id": index,
            "name": device.get("name", "?"),
            "inputs": int(device.get("max_input_channels", 0)),
            "outputs": int(device.get("max_output_channels", 0)),
            "machine": (machine := identify(device.get("name", "?"))) and machine.name,
        }
        for index, device in enumerate(devices)
    ]
    try:
        import mido

        inputs, outputs = set(mido.get_input_names()), set(mido.get_output_names())
    except Exception:
        inputs, outputs = set(), set()
    midi = [{"name": name, "input": name in inputs, "output": name in outputs} for name in sorted(inputs | outputs)]
    return DeviceList([entry for entry in audio if entry["inputs"] or entry["outputs"]], midi)
