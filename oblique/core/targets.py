"""Render targets that are made once and reused, so that a warmed-up frame creates no GPU objects.

A :class:`TargetPool` belongs to one GL context. It leases two kinds of :class:`Target`:

* transient ones, for a pass drawn and read within a frame, which return to a free list when the frame ends;
* persistent ones, for ping-pong and history buffers, which stay with their owner until released.

It also makes the targets that their holder releases itself, so that every target is counted in one place.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import moderngl
import numpy as np

DEFAULT_FORMAT = "rgba16f"
_FORMATS = {"rgba8": ("f1", 4), "rgba16f": ("f2", 8), "rgba32f": ("f4", 16)}  # dtype, bytes per pixel
_NUMPY_DTYPES = {"f1": np.uint8, "f2": np.float16, "f4": np.float32}

# Owners whose persistent targets the next end_frame() releases. Finalisers run on any thread, so they
# only append here.
released_owners: deque[int] = deque()


def read_pixels(texture: moderngl.Texture) -> np.ndarray:
    """The texels of an RGBA texture of any pool format, as float32 ``(H, W, 4)`` with the bottom row first."""
    texels = np.frombuffer(texture.read(), dtype=_NUMPY_DTYPES[texture.dtype]).reshape(*texture.size[::-1], 4)
    pixels = texels.astype(np.float32)
    return pixels / 255.0 if texture.dtype == "f1" else pixels


@dataclass(eq=False)
class Target:
    """A texture and the framebuffer that draws into it."""

    texture: moderngl.Texture
    fbo: moderngl.Framebuffer
    width: int
    height: int
    fmt: str
    filter: int


@dataclass
class PoolStats:
    created: int = 0  # GL textures and framebuffers made so far
    alive: int = 0  # targets not yet released
    bytes: int = 0  # texture memory alive, level 0 only


class TargetPool:
    """The render targets of one GL context, which must be current whenever a method is called."""

    def __init__(self, ctx: moderngl.Context) -> None:
        self.ctx = ctx
        self.stats = PoolStats()
        self._frame = 0  # frame ends seen
        self._leased: list[Target] = []
        self._free: dict[tuple[int, int, str, int], list[tuple[Target, int]]] = {}  # with the frame it came back
        self._persistent: dict[tuple[int, str, int, int, str, int], Target] = {}

    def acquire(self, width: int, height: int, fmt: str, filter: int) -> Target:
        """Lease a target until the next frame ends. Its contents are undefined."""
        target = self._take(width, height, fmt, filter)
        self._leased.append(target)
        return target

    def acquire_persistent(self, owner: int, slot: str, width: int, height: int, fmt: str, filter: int) -> Target:
        """Return the target that *owner* keeps under *slot* at this size, format and filter.

        It holds zeros when first handed out, and afterwards whatever was last drawn into it.
        """
        key = (owner, slot, width, height, fmt, filter)
        target = self._persistent.get(key)
        if target is None:
            target = self._persistent[key] = self._take(width, height, fmt, filter)
            target.fbo.clear(0.0, 0.0, 0.0, 0.0)
        return target

    def release_persistent(self, owner: int, slot: str, width: int, height: int) -> None:
        """Give up the targets of *slot* at one size. They can be leased again after the next frame ends."""
        prefix = (owner, slot, width, height)
        for key in [key for key in self._persistent if key[:4] == prefix]:
            self._leased.append(self._persistent.pop(key))

    def create(self, width: int, height: int, fmt: str, filter: int) -> Target:
        """Make a target that stays until the caller passes it to :meth:`release`.

        It is never leased out, and :meth:`release_all` leaves it alone.
        """
        if fmt not in _FORMATS:
            raise ValueError(f"Unknown texture format {fmt!r}. Use one of: {', '.join(_FORMATS)}.")
        dtype, pixel_bytes = _FORMATS[fmt]
        texture = self.ctx.texture((width, height), 4, dtype=dtype, alignment=1)
        texture.filter = (filter, filter)
        texture.repeat_x = False
        texture.repeat_y = False
        target = Target(texture, self.ctx.framebuffer(color_attachments=[texture]), width, height, fmt, filter)
        self.stats.created += 2
        self.stats.alive += 1
        self.stats.bytes += width * height * pixel_bytes
        return target

    def release(self, target: Target) -> None:
        """Free a target made by :meth:`create`."""
        target.fbo.release()
        target.texture.release()
        self.stats.alive -= 1
        self.stats.bytes -= target.width * target.height * _FORMATS[target.fmt][1]

    def release_owner(self, uid: int) -> None:
        """Release every persistent target of *uid* at the next :meth:`end_frame`."""
        released_owners.append(uid)

    def count_image(self, nbytes: int) -> None:
        """Include in the stats a texture that a module uploaded itself."""
        self.stats.created += 1
        self.stats.bytes += nbytes

    def end_frame(self) -> None:
        """Take back the transient leases, release what dead owners held, and :meth:`trim`."""
        self._frame += 1
        while released_owners:
            owner = released_owners.popleft()
            for key in [key for key in self._persistent if key[0] == owner]:
                self.release(self._persistent.pop(key))
        for target in self._leased:
            key = (target.width, target.height, target.fmt, target.filter)
            self._free.setdefault(key, []).append((target, self._frame))
        self._leased.clear()
        self.trim()

    def trim(self, max_idle_frames: int = 600) -> None:
        """Release the free targets that no one has leased for *max_idle_frames* frames."""
        for key, entries in list(self._free.items()):
            # Leases come off the end and returns go onto it, so the longest idle are at the front.
            while entries and self._frame - entries[0][1] >= max_idle_frames:
                self.release(entries.pop(0)[0])
            if not entries:
                del self._free[key]

    def release_all(self) -> None:
        """Release every target the pool keeps track of, leased ones included."""
        free = [target for entries in self._free.values() for target, _ in entries]
        for target in [*self._leased, *self._persistent.values(), *free]:
            self.release(target)
        self._leased.clear()
        self._persistent.clear()
        self._free.clear()

    def _take(self, width: int, height: int, fmt: str, filter: int) -> Target:
        entries = self._free.get((width, height, fmt, filter))
        return entries.pop()[0] if entries else self.create(width, height, fmt, filter)
