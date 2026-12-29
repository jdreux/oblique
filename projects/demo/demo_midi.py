from oblique.core.errors import CliError, ExitCode
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.midi.core.midi_input import MidiInput
from oblique.modules.core.base_av_module import BaseAVModule
from oblique.modules.utility.debug import DebugModule, DebugParams


def oblique_patch(width: int, height: int) -> ObliquePatch:

    midi_input = MidiInput(port_name="IAC Driver Bus 1")

    try:
        midi_input.start()
    except Exception as exc:
        raise CliError(
            cause=f"MIDI port '{midi_input.port_name}' could not be opened: {exc}",
            hint="Enable the IAC driver in Audio MIDI Setup (macOS), or edit port_name in the patch. "
            "'oblique list-devices' lists the ports.",
            exit_code=ExitCode.DEVICE,
        ) from exc

    debug_module = DebugModule(
        DebugParams(
            width=width,
            height=height,
        )
    )

    def _tick_callback(t: float) -> BaseAVModule:
        return debug_module

    return ObliquePatch(
        tick_callback=_tick_callback,
    )
