"""Whether anything of a window can be seen, as macOS tells it."""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
from functools import cache
from typing import Any

import glfw  # type: ignore

_VISIBLE = 1 << 1  # NSWindowOcclusionStateVisible


def is_covered(window: "glfw._GLFWwindow") -> bool | None:
    """True while other windows, another space or a locked screen hide *window*. ``None`` except on macOS.

    macOS does not hold the swaps of such a window to the display, so its frames are timed differently.
    Call it on the main thread.
    """
    if sys.platform != "darwin":
        return None
    ask, selector = _question()
    return not ask(glfw.get_cocoa_window(window), selector) & _VISIBLE


@cache
def _question() -> tuple[Any, int]:
    """The function that sends a message to an Objective-C object, and the message ``occlusionState``."""
    objc = ctypes.CDLL(ctypes.util.find_library("objc"))
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    ask = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    return ask, objc.sel_registerName(b"occlusionState")
