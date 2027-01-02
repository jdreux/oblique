"""Render targets that are made once and reused, so that a warmed-up frame creates no GPU objects.

A :class:`TargetPool` belongs to one GL context. It leases two kinds of :class:`Target`:

* transient ones, for a pass drawn and read within a frame, which return to a free list when the frame ends;
* persistent ones, for ping-pong and history buffers, which stay with their owner until released.

It also makes the targets that their holder releases itself, and uploads the images of modules, so that
everything is counted in one place.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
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
    return unpack_pixels(texture.read(), texture.size, texture.dtype)


def unpack_pixels(data: bytes, size: tuple[int, int], dtype: str) -> np.ndarray:
    """What :func:`read_pixels` gives, from what the texture's ``read()`` gave. Needs no GL context."""
    texels = np.frombuffer(data, dtype=_NUMPY_DTYPES[dtype]).reshape(*size[::-1], 4)
    pixels = texels.astype(np.float32)
    return pixels / 255.0 if dtype == "f1" else pixels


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


_Key = tuple[int, str, int, int, str, int]  # owner, slot, width, height, format, filter


class TargetPool:
    """The render targets of one GL context, which must be current whenever a method is called."""

    def __init__(self, ctx: moderngl.Context) -> None:
        self.ctx = ctx
        self.stats = PoolStats()
        self._frame = 0  # frame ends seen
        self._leased: list[Target] = []
        self._free: dict[tuple[int, int, str, int], list[tuple[Target, int]]] = {}  # with the frame it came back
        self._persistent: dict[_Key, Target] = {}
        self._moved: dict[int, set[_Key]] = {}  # by new owner: targets from move_owner() not yet asked for
        self._asking: set[int] = set()  # of those owners, the ones that have asked for any in this frame
        self._images: dict[int, list[moderngl.Texture]] = {}  # by owner
        self._in_scratch = False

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
        if owner in self._moved:
            self._moved[owner].discard(key)
            self._asking.add(owner)
        return target

    def keeps_history(self, owner: int) -> bool:
        """Whether *owner* has targets that stay from frame to frame."""
        return any(key[0] == owner for key in self._persistent)

    def clear_persistent(self) -> None:
        """Zero every persistent target, as it was when first handed out."""
        for target in self._persistent.values():
            target.fbo.clear(0.0, 0.0, 0.0, 0.0)

    def move_owner(self, old: int, new: int) -> None:
        """Give *new*, which has no targets yet, the persistent targets of *old*.

        Those it does not ask for in the first frame in which it asks for any are released, such as
        those of a pass it does not have or draws in another format.
        """
        keys = [key for key in self._persistent if key[0] == old]
        for key in keys:
            self._persistent[(new, *key[1:])] = self._persistent.pop(key)
        self._moved.pop(old, None)
        self._moved[new] = {(new, *key[1:]) for key in keys}

    def release_all_but(self, owners: set[int]) -> None:
        """Release at once the persistent targets and images of everyone but *owners*."""
        self._release_owned_by({key[0] for key in self._persistent}.union(self._images) - owners)

    def release_persistent_of(self, owner: int) -> None:
        """Release the persistent targets of *owner* at once, leaving its images. Call it between two frames."""
        for key in [key for key in self._persistent if key[0] == owner]:
            self.release(self._persistent.pop(key))
        self._moved.pop(owner, None)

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

    def upload(self, owner: int, width: int, height: int, data: bytes) -> moderngl.Texture:
        """Make an RGBA texture of 8-bit *data* that is released with the persistent targets of *owner*."""
        texture = self.ctx.texture((width, height), 4, data)
        self._images.setdefault(owner, []).append(texture)
        self.stats.created += 1
        self.stats.bytes += width * height * 4
        return texture

    @contextmanager
    def scratch(self) -> Iterator[None]:
        """Release at the end of the block whatever was made inside it, leaving the rest untouched.

        For frames that are drawn only to see whether they can be. Open it between two frames.
        """
        outside = self._leased, self._free, self._persistent, self._images, self._moved
        self._leased, self._free, self._persistent, self._images, self._moved = [], {}, {}, {}, {}
        self._in_scratch = True
        try:
            yield
        finally:
            self.release_all_but(set())
            self.release_all()
            self._leased, self._free, self._persistent, self._images, self._moved = outside
            self._in_scratch = False

    def end_frame(self) -> None:
        """Take back the transient leases, release what dead owners held, and :meth:`trim`."""
        self._frame += 1
        if not self._in_scratch:  # the targets of an owner that died in the meantime are out of reach there
            self.release_dead_owners()
        for owner in self._asking:
            for key in self._moved.pop(owner, set()) & self._persistent.keys():
                self.release(self._persistent.pop(key))
        self._asking.clear()
        for target in self._leased:
            key = (target.width, target.height, target.fmt, target.filter)
            self._free.setdefault(key, []).append((target, self._frame))
        self._leased.clear()
        self.trim()

    def release_dead_owners(self) -> None:
        """Release what modules held that are gone or were passed to :meth:`release_owner`."""
        dead = set()
        while released_owners:
            dead.add(released_owners.popleft())
        self._release_owned_by(dead)

    def _release_owned_by(self, owners: set[int]) -> None:
        for key in [key for key in self._persistent if key[0] in owners]:
            self.release(self._persistent.pop(key))
        for owner in owners:
            self._moved.pop(owner, None)
            for texture in self._images.pop(owner, ()):
                self.stats.bytes -= texture.width * texture.height * 4
                texture.release()

    def trim(self, max_idle_frames: int = 600) -> None:
        """Release the free targets that no one has leased for *max_idle_frames* frames."""
        for key, entries in list(self._free.items()):
            # Leases come off the end and returns go onto it, so the longest idle are at the front.
            while entries and self._frame - entries[0][1] >= max_idle_frames:
                self.release(entries.pop(0)[0])
            if not entries:
                del self._free[key]

    def release_all(self) -> None:
        """Release every target the pool keeps track of, leased ones included. Images stay with their owners."""
        free = [target for entries in self._free.values() for target, _ in entries]
        for target in [*self._leased, *self._persistent.values(), *free]:
            self.release(target)
        self._leased.clear()
        self._persistent.clear()
        self._free.clear()
        self._moved.clear()
        self._asking.clear()

    def _take(self, width: int, height: int, fmt: str, filter: int) -> Target:
        entries = self._free.get((width, height, fmt, filter))
        return entries.pop()[0] if entries else self.create(width, height, fmt, filter)
