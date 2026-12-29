"""What a running show can do beyond the control server's own methods. One file per feature.

Each file has a function ``install(show)``, called once when the show opens, in the order of the file
names, before the first frame and before any client is answered. Both ``oblique start`` and
``oblique live`` run it, also with ``--no-control``. A new feature is a new file here and nothing else::

    def install(show: Show) -> None:
        def go(name: str, fade_s: float = 1.0) -> dict:
            show.runner.go(name, fade_s)
            return {"name": name}

        show.server.register("scene.go", go)   # a method, already listed in protocol.METHODS
        show.on_frame(fader.advance)           # work before every frame; gets the seconds passed
        show.on_close(fader.stop)              # when the show ends
        show.server.set_status("scene", None)  # state that clients are told of when it changes

``tests/control/test_protocol_doc.py`` fails until ``docs/control-protocol.md`` describes the method.
"""

from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from oblique.control.show import Show


def install_all(show: Show) -> None:
    for name in sorted(entry.name for entry in iter_modules(__path__)):
        import_module(f"{__name__}.{name}").install(show)
