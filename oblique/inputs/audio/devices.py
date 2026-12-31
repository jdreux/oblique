"""What the open sound streams of this process share: a lock, and the refresh of the device list.

PortAudio lists the devices once, when it starts. ``sounddevice`` has no public call to list them
again, so :func:`refresh` ends PortAudio and starts it anew (``sd._terminate()`` and
``sd._initialize()``). That closes every stream of the process, so each :class:`Holder` closes its
own first and opens it again afterwards. All opening and listing holds :data:`lock`.

``sounddevice`` ends PortAudio when Python exits, whatever other threads are doing in it, which
crashes the process. :func:`guard_exit` puts :func:`shut_down` in the place of that.

Importing this module does not load ``sounddevice``.
"""

from __future__ import annotations

import atexit
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from oblique.core.logger import warning

lock = threading.RLock()

# While another stream works, it is interrupted for a refresh no more often than this.
_BUSY_REFRESH_SECONDS = 10.0

_holders: list[Holder] = []
_refreshed = float("-inf")
_closing = False  # the process ends: PortAudio is not started anew
_guarded: list[Any] = []

# How long the end of the process waits for the threads that are inside PortAudio.
_EXIT_SECONDS = 3.0
_missing_ok: bool | None = None  # None: no show is running


class Holder(Protocol):
    """What has a stream open, or wants one."""

    @property
    def healthy(self) -> bool:
        """Whether an interruption would be heard or seen."""

    @property
    def lost(self) -> bool:
        """Whether its device is gone."""

    def suspend(self) -> bool:
        """Close the stream until :meth:`resume`. False if that cannot be done now."""

    def resume(self) -> None: ...

    def stop(self) -> None: ...


def add(holder: Holder) -> None:
    with lock:
        if holder not in _holders:
            _holders.append(holder)


def remove(holder: Holder) -> None:
    with lock:
        if holder in _holders:
            _holders.remove(holder)


def any_lost() -> bool:
    """Whether a device that the process uses is gone. Never waits."""
    return any(holder.lost for holder in tuple(_holders))


def set_missing_ok(missing_ok: bool | None) -> bool | None:
    """Say whether a device that is not there is waited for (a show) or is an error (everything else).

    ``None`` says that there is no show.

    Returns what was set before.
    """
    global _missing_ok
    previous, _missing_ok = _missing_ok, missing_ok
    return previous


def missing_ok() -> bool:
    return bool(_missing_ok)


def in_show() -> bool:
    """Whether a show is running or being loaded, which may listen to a live device."""
    return _missing_ok is not None


def refresh(sd: Any, caller: Holder | None = None) -> bool:
    """Make PortAudio list the devices again. *caller* has closed its own stream already.

    Returns False if it was put off: a working stream was interrupted a short while ago, one of the
    streams cannot be closed now, or the process ends.
    """
    global _refreshed
    with lock:
        if _closing:
            return False
        others = [holder for holder in _holders if holder is not caller]
        if any(holder.healthy for holder in others) and time.monotonic() - _refreshed < _BUSY_REFRESH_SECONDS:
            return False
        terminate = getattr(sd, "_terminate", None)
        suspended: list[Holder] = []
        try:
            for holder in others:
                suspended.append(holder)
                if not holder.suspend():
                    return False
            if terminate is not None:
                _refreshed = time.monotonic()
                try:
                    terminate()
                except Exception as exc:
                    warning(f"PortAudio did not end cleanly: {exc}")
                try:
                    sd._initialize()
                except Exception as exc:
                    warning(f"PortAudio did not start again: {exc}")
        finally:
            for holder in suspended:
                holder.resume()
        return True


def guard_exit(sd: Any) -> None:
    """Have :func:`shut_down` end PortAudio at exit, instead of *sd*'s own handler. Call it once *sd* is loaded."""
    end = getattr(sd, "_exit_handler", None)
    with lock:
        if end is None or sd in _guarded:
            return
        _guarded.append(sd)
    atexit.unregister(end)
    atexit.register(shut_down, end)


def shut_down(end: Callable[[], None]) -> bool:
    """Stop every holder, then call *end*, which ends PortAudio.

    If a thread is still inside PortAudio after a few seconds, as one can be when the device is gone,
    *end* is not called and False is returned: the system takes everything back with the process.
    """
    global _closing
    _closing = True
    deadline = time.monotonic() + _EXIT_SECONDS

    def free() -> bool:
        return lock.acquire(timeout=max(0.0, deadline - time.monotonic()))

    for holder in tuple(_holders):
        if not free():  # stop() may wait for the lock without end
            return False
        lock.release()
        try:
            holder.stop()
        except Exception as exc:
            warning(f"A sound stream did not stop cleanly: {exc}")
    while _holders and time.monotonic() < deadline:
        time.sleep(0.01)
    if not free():
        return False
    if _holders:
        lock.release()
        return False
    end()  # the lock is kept, so that no thread enters PortAudio after this
    return True


def stop_all() -> None:
    """Stop every holder. For tests."""
    global _refreshed
    for holder in tuple(_holders):
        holder.stop()
        remove(holder)
    _refreshed = float("-inf")
