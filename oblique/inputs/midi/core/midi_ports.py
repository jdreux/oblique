"""The MIDI input ports that a running show listens to.

Only this file opens and reads them. :class:`MidiPorts` takes its *backend*, :mod:`mido` by default,
so that a test can stand in for the hardware with anything that has ``get_input_names()`` and
``open_input(name)``, whose ports have ``iter_pending()`` and ``close()``.
"""

from __future__ import annotations

import re
import threading
from typing import Any

import mido

from oblique.core.logger import debug, info, warning

_ALSA_NUMBERS = re.compile(r" \d+:\d+$")  # ALSA appends them, and they change between runs


def device_name(port: str) -> str:
    """The name a mapping is stored under for the port that the system calls *port*."""
    return _ALSA_NUMBERS.sub("", port)


class MidiPorts:
    """
    The input ports whose names match *wanted*: ``all``, ``none`` or a part of a name, in any case.

    :meth:`open` and :meth:`read` log what fails and go on: a controller never stops a show.
    :meth:`watch` looks every second for ports that have gone or come.
    """

    def __init__(self, wanted: str = "all", backend: Any = None) -> None:
        self.wanted = wanted
        self._backend = backend if backend is not None else mido
        self._ports: dict[str, Any] = {}  # by the system's name
        self._seen: set[str] = set()  # device names that have been open
        self._complaints: set[str] = set()  # each is made once, until the matter is over
        self._scanning = threading.Lock()  # one scan at a time; reading does not take it
        self._halt = threading.Event()
        self._watcher: threading.Thread | None = None
        self.version = 0  # grows when the open ports change

    @property
    def devices(self) -> list[str]:
        """The names of the open ports, as mappings have them."""
        return [device_name(name) for name in self._ports]

    @property
    def lost(self) -> list[str]:
        """The devices that were open and are gone, or the wanted part of a name that matches none."""
        if self.wanted.lower() == "none":
            return []
        open_now = set(self.devices)
        missing = sorted(self._seen - open_now)
        if not missing and not open_now and self.wanted.lower() != "all":
            return [self.wanted]
        return missing

    @property
    def state(self) -> str:
        """``lost``, ``ok`` with a port open, or ``none``."""
        return "lost" if self.lost else "ok" if self._ports else "none"

    def open(self) -> None:
        """Open every matching port that is not open yet, and close those that the system lists no more."""
        if self.wanted.lower() == "none":
            return
        with self._scanning:
            try:
                names = list(self._backend.get_input_names())
            except Exception as exc:
                self._complain("list", f"No MIDI: the inputs cannot be listed: {type(exc).__name__}: {exc}")
                return
            self._complaints.discard("list")
            for name in [name for name in list(self._ports) if name not in names]:
                warning(f"The MIDI input '{name}' is gone. Looking for it once a second.")
                self._drop(name)
            part = "" if self.wanted.lower() == "all" else self.wanted.lower()
            matching = [name for name in dict.fromkeys(names) if part in name.lower()]
            if part and not matching:
                found = ", ".join(names) if names else "none"
                self._complain("match", f"No MIDI input matches '{self.wanted}'. The inputs: {found}.")
            else:
                self._complaints.discard("match")
            for name in matching:
                if name in self._ports:
                    continue
                try:
                    self._ports[name] = self._backend.open_input(name)
                except Exception as exc:
                    self._complain(name, f"The MIDI input '{name}' cannot be opened: {type(exc).__name__}: {exc}")
                else:
                    self._complaints.discard(name)
                    self._seen.add(device_name(name))
                    self.version += 1
                    info(f"MIDI input: {name}")

    def available(self) -> list[str]:
        """The names of every input that the system lists now, whether *wanted* or not."""
        try:
            return list(dict.fromkeys(device_name(name) for name in self._backend.get_input_names()))
        except Exception as exc:
            self._complain("list", f"No MIDI: the inputs cannot be listed: {type(exc).__name__}: {exc}")
            return []

    def listen_to(self, wanted: str) -> None:
        """Open what matches *wanted* from now on, and close the rest."""
        with self._scanning:
            self.wanted = wanted
            self._seen.clear()
            part = "" if wanted.lower() == "all" else wanted.lower()
            for name in list(self._ports):
                if part == "none" or part not in name.lower():
                    self._drop(name)
            self._seen.update(self.devices)
            self.version += 1  # what is lost may have changed too
        self.open()
        self.watch()

    def watch(self, interval: float = 1.0) -> None:
        """:meth:`open` every *interval* seconds on a thread of its own, until :meth:`close`."""
        if self.wanted.lower() == "none" or self._watcher is not None:
            return

        def look() -> None:
            # Ten times less often while the system cannot even list: ALSA prints to stderr each time.
            while not self._halt.wait(interval * (10 if "list" in self._complaints else 1)):
                try:
                    self.open()
                except Exception as exc:
                    debug(f"Looking for MIDI inputs: {type(exc).__name__}: {exc}")

        self._halt.clear()
        self._watcher = threading.Thread(target=look, name="midi-watcher", daemon=True)
        self._watcher.start()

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
        self._halt.set()
        if self._watcher is not None:
            self._watcher.join(timeout=2.0)
            self._watcher = None
        for name in list(self._ports):
            self._drop(name)

    def _complain(self, about: str, message: str) -> None:
        if about not in self._complaints:
            self._complaints.add(about)
            warning(message)

    def _drop(self, name: str) -> None:
        port = self._ports.pop(name, None)
        if port is None:
            return
        self.version += 1
        try:
            port.close()
        except Exception as exc:
            warning(f"Closing the MIDI input '{name}' failed: {type(exc).__name__}: {exc}")
