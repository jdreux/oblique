"""The keys of the output window, which often has the focus on stage.

Escape is not among them: it does nothing here.
"""

from __future__ import annotations

from collections.abc import Callable

import glfw  # type: ignore

from oblique.core.logger import error

# (key, modifiers held) -> the name of the action, see oblique.control.actions
WINDOW_KEYS: dict[tuple[int, int], str] = {
    (glfw.KEY_B, 0): "blackout",
    (glfw.KEY_F, 0): "freeze",
    (glfw.KEY_P, glfw.MOD_CONTROL): "panic",
}
# Caps lock and num lock do not count.
_MODIFIERS = glfw.MOD_SHIFT | glfw.MOD_CONTROL | glfw.MOD_ALT | glfw.MOD_SUPER


def action_for(key: int, mods: int) -> str | None:
    """The action of *key* pressed with the modifiers *mods*, or ``None``."""
    return WINDOW_KEYS.get((key, mods & _MODIFIERS))


def listen(window: "glfw._GLFWwindow", run: Callable[[str], object]) -> None:
    """Call *run* with the action of each key that is pressed in *window*, once per press."""

    def on_key(window: object, key: int, scancode: int, action: int, mods: int) -> None:
        name = action_for(key, mods) if action == glfw.PRESS else None
        if name is None:
            return
        try:
            run(name)
        except Exception as exc:  # it would surface in poll_events and end the show
            error(f"The key for '{name}' failed: {type(exc).__name__}: {exc}")

    glfw.set_key_callback(window, on_key)
