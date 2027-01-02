"""Whether anything of a window, or of the screen, can be seen, as macOS tells it."""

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


def screen_fault() -> str | None:
    """Why nobody can see the screen now: ``off`` or ``locked``. ``None`` if neither is known, as on other systems."""
    if sys.platform != "darwin":
        return None
    try:
        return _screen_fault()
    except (OSError, AttributeError):  # another macOS may not have these functions
        return None


def _screen_fault() -> str | None:
    frameworks = "/System/Library/Frameworks"
    graphics = ctypes.CDLL(f"{frameworks}/ApplicationServices.framework/ApplicationServices")
    foundation = ctypes.CDLL(f"{frameworks}/CoreFoundation.framework/CoreFoundation")
    pointer, number = ctypes.c_void_p, ctypes.c_uint32
    graphics.CGMainDisplayID.restype = number
    graphics.CGDisplayIsAsleep.argtypes = [number]
    graphics.CGDisplayIsAsleep.restype = number
    graphics.CGSessionCopyCurrentDictionary.restype = pointer
    foundation.CFStringCreateWithCString.argtypes = [pointer, ctypes.c_char_p, number]
    foundation.CFStringCreateWithCString.restype = pointer
    foundation.CFDictionaryContainsKey.argtypes = [pointer, pointer]
    foundation.CFDictionaryContainsKey.restype = ctypes.c_ubyte
    foundation.CFRelease.argtypes = [pointer]

    locked = False
    session = graphics.CGSessionCopyCurrentDictionary()
    if session:
        key = foundation.CFStringCreateWithCString(None, b"CGSSessionScreenIsLocked", 0x08000100)  # UTF-8
        locked = bool(foundation.CFDictionaryContainsKey(session, key))  # there only while it is locked
        foundation.CFRelease(key)
        foundation.CFRelease(session)
    if locked:
        return "locked"
    return "off" if graphics.CGDisplayIsAsleep(graphics.CGMainDisplayID()) else None


@cache
def _question() -> tuple[Any, int]:
    """The function that sends a message to an Objective-C object, and the message ``occlusionState``."""
    objc = ctypes.CDLL(ctypes.util.find_library("objc"))
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    ask = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    return ask, objc.sel_registerName(b"occlusionState")
