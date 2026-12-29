"""MIDI controllers that move values."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from oblique.control.show import Show


def install(show: Show) -> None:
    show.on_frame(lambda dt: show.midi.poll())
