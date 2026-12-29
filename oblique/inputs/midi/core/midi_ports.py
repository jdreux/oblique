"""The MIDI input ports that a running show listens to.

Only this file opens and reads them. :class:`MidiPorts` takes its *backend*, :mod:`mido` by default,
so that a test can stand in for the hardware with anything that has ``get_input_names()`` and
``open_input(name)``, whose ports have ``iter_pending()`` and ``close()``.
"""

from __future__ import annotations

import re
from typing import Any

import mido

from oblique.core.logger import info, warning

_ALSA_NUMBERS = re.compile(r" \d+:\d+$")  # ALSA appends them, and they change between runs


def device_name(port: str) -> str:
    """The name a mapping is stored under for the port that the system calls *port*."""
    return _ALSA_NUMBERS.sub("", port)


class MidiPorts:
    """
    The input ports whose names match *wanted*: ``all``, ``none`` or a part of a name, in any case.

    :meth:`open` and :meth:`read` log what fails and go on: a controller never stops a show.
    """

    def __init__(self, wanted: str = "all", backend: Any = None) -> None:
        self.wanted = wanted
        self._backend = backend if backend is not None else mido
        self._ports: dict[str, Any] = {}  # by the system's name

    @property
    def devices(self) -> list[str]:
        """The names of the open ports, as mappings have them."""
        return [device_name(name) for name in self._ports]

    def open(self) -> None:
        """Open every matching port that is not open yet."""
        if self.wanted.lower() == "none":
            return
        try:
            names = list(self._backend.get_input_names())
        except Exception as exc:
            warning(f"No MIDI: the inputs cannot be listed: {type(exc).__name__}: {exc}")
            return
        part = "" if self.wanted.lower() == "all" else self.wanted.lower()
        matching = [name for name in dict.fromkeys(names) if part in name.lower()]
        if part and not matching:
            found = ", ".join(names) if names else "none"
            warning(f"No MIDI input matches '{self.wanted}'. The inputs: {found}.")
        for name in matching:
            if name in self._ports:
                continue
            try:
                self._ports[name] = self._backend.open_input(name)
            except Exception as exc:
                warning(f"The MIDI input '{name}' cannot be opened: {type(exc).__name__}: {exc}")
            else:
                info(f"MIDI input: {name}")

    def read(self) -> list[tuple[str, Any]]:
        """The messages that came since the last call, each with its device name. Never waits."""
        messages: list[tuple[str, Any]] = []
        for name, port in list(self._ports.items()):
            try:
                messages.extend((device_name(name), message) for message in port.iter_pending())
            except Exception as exc:
                warning(f"The MIDI input '{name}' failed and is closed: {type(exc).__name__}: {exc}")
                self._drop(name)
        return messages

    def close(self) -> None:
        for name in list(self._ports):
            self._drop(name)

    def _drop(self, name: str) -> None:
        try:
            self._ports.pop(name).close()
        except Exception as exc:
            warning(f"Closing the MIDI input '{name}' failed: {type(exc).__name__}: {exc}")
