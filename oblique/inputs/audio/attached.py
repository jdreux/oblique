"""Which sound inputs are plugged in now, asked without disturbing the sound.

PortAudio lists the devices once, and listing them again interrupts every stream of the process
(:mod:`oblique.inputs.audio.devices`). So on macOS this asks Core Audio itself, which keeps its list up
to date. Elsewhere, or if that fails, it is PortAudio's list: a device plugged in later is then missing
until PortAudio is started anew.
"""

from __future__ import annotations

import ctypes
import struct
import sys
from dataclasses import dataclass
from functools import cache
from typing import Any

from oblique.core.logger import debug

from . import devices


@dataclass(frozen=True)
class Attached:
    name: str
    inputs: int  # channels that it sends now


def attached_inputs() -> list[Attached]:
    """Every device that has inputs. It may take some milliseconds, so not for the render thread."""
    if sys.platform == "darwin":
        try:
            return _core_audio()
        except (OSError, AttributeError) as exc:
            debug(f"Core Audio does not say what is plugged in: {exc}")
    return _port_audio()


def _port_audio() -> list[Attached]:
    try:
        import sounddevice

        with devices.lock:
            listed = list(sounddevice.query_devices())
    except Exception as exc:  # without a sound system nothing is plugged in
        debug(f"PortAudio does not say what is plugged in: {exc}")
        return []
    return [Attached(str(d["name"]), int(d["max_input_channels"])) for d in listed if d["max_input_channels"] > 0]


# -- Core Audio (AudioHardware.h, CoreAudioBaseTypes.h, CFString.h) ------------

_SYSTEM = 1  # kAudioObjectSystemObject
_UTF8 = 0x08000100  # kCFStringEncodingUTF8
_NAME_BYTES = 512


class _Address(ctypes.Structure):
    """AudioObjectPropertyAddress"""

    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


class _Buffer(ctypes.Structure):
    """AudioBuffer"""

    _fields_ = [("channels", ctypes.c_uint32), ("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


class _BufferList(ctypes.Structure):
    """AudioBufferList, whose array is as long as ``count`` says"""

    _fields_ = [("count", ctypes.c_uint32), ("first", _Buffer * 1)]


def _four(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


@cache
def _libraries() -> tuple[Any, Any]:
    audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    text = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    u32, pointer = ctypes.c_uint32, ctypes.c_void_p
    audio.AudioObjectGetPropertyDataSize.argtypes = [u32, pointer, u32, pointer, pointer]
    audio.AudioObjectGetPropertyData.argtypes = [u32, pointer, u32, pointer, pointer, pointer]
    audio.AudioObjectSetPropertyData.argtypes = [u32, pointer, u32, pointer, u32, pointer]
    text.CFStringGetCString.argtypes = [pointer, ctypes.c_char_p, ctypes.c_long, u32]
    text.CFStringGetCString.restype = ctypes.c_ubyte
    text.CFRelease.argtypes = [pointer]
    text.CFRelease.restype = None
    # Without a run loop of its own Core Audio never hears of changes in a process that has none
    none = pointer(None)
    address = _Address(_four("rnlp"), _four("glob"), 0)
    audio.AudioObjectSetPropertyData(_SYSTEM, ctypes.byref(address), 0, None, ctypes.sizeof(none), ctypes.byref(none))
    return audio, text


def _property(thing: int, selector: str, scope: str = "glob") -> bytes | None:
    """A property as it is in memory, or ``None`` if *thing* has no such one, or has just gone."""
    audio, _ = _libraries()
    address, size = _Address(_four(selector), _four(scope), 0), ctypes.c_uint32()
    if audio.AudioObjectGetPropertyDataSize(thing, ctypes.byref(address), 0, None, ctypes.byref(size)):
        return None
    data = ctypes.create_string_buffer(max(1, size.value))
    if audio.AudioObjectGetPropertyData(thing, ctypes.byref(address), 0, None, ctypes.byref(size), data):
        return None
    return data.raw[: size.value]


def _core_audio() -> list[Attached]:
    numbers = _property(_SYSTEM, "dev#")
    if numbers is None:
        raise OSError("it gives no list of devices")
    found = []
    for (device,) in struct.iter_unpack("=I", numbers):
        name, inputs = _name(device), _inputs(device)
        if name and inputs:
            found.append(Attached(name, inputs))
    return found


def _name(device: int) -> str | None:
    held = _property(device, "lnam")
    if held is None or len(held) != ctypes.sizeof(ctypes.c_void_p):
        return None
    _, text = _libraries()
    string = ctypes.c_void_p.from_buffer_copy(held)
    if not string:
        return None
    words = ctypes.create_string_buffer(_NAME_BYTES)
    told = text.CFStringGetCString(string, words, _NAME_BYTES, _UTF8)
    text.CFRelease(string)
    return words.value.decode("utf-8", "replace") if told else None


def _inputs(device: int) -> int:
    streams = _property(device, "slay", "inpt")
    if streams is None or len(streams) < ctypes.sizeof(ctypes.c_uint32):
        return 0
    (count,) = struct.unpack_from("=I", streams)
    start, step = _BufferList.first.offset, ctypes.sizeof(_Buffer)
    count = min(count, (len(streams) - start) // step)
    return sum(_Buffer.from_buffer_copy(streams, start + index * step).channels for index in range(count))
