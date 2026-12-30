"""End a tool call that takes too long, so that a server's only worker thread is free for the next one."""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from typing import TypeVar

from oblique.core.errors import ObliqueError

T = TypeVar("T")

AGAIN_SECONDS = 5.0  # until a call that goes on is interrupted once more


class _Interrupted(BaseException):
    """Raised inside the call. Not an :class:`Exception`, so that a patch's own handlers let it through."""


class TimeLimit:
    """
    Runs one piece of work and raises ``TIME_LIMIT`` in it after *seconds*, or on :meth:`interrupt`.

    It works between two steps of Python code. One long call into other code, such as a sleep or a
    shader that never ends, is not ended before it returns.
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._lock = threading.Lock()  # guards the two below
        self._thread: int | None = None  # the one that works, while it does
        self._fired = False
        self._due = threading.Event()
        self._over = threading.Event()

    def interrupt(self) -> None:
        """End the work now, or as soon as it starts. Any thread may call this."""
        self._due.set()

    def run(self, work: Callable[[], T]) -> T:
        """The result of *work*, which runs on this thread. For one use."""
        watcher = threading.Thread(target=self._watch, name="time-limit", daemon=True)
        try:
            try:
                self._thread = threading.get_ident()
                watcher.start()
                return work()
            finally:
                self._end()
        except _Interrupted:
            self._end()  # it may have struck inside the one above
            raise ObliqueError(
                "TIME_LIMIT",
                f"The call was ended: it may take {self.seconds:g} s.",
                "Ask for a smaller size, a shorter span or a lower fps, or look for a loop in the patch that never "
                "ends. 'oblique mcp --time-limit SECONDS' allows more.",
            ) from None

    def _watch(self) -> None:
        self._due.wait(self.seconds)
        while not self._over.is_set():
            with self._lock:
                if self._thread is not None:
                    self._fired = True
                    _raise_in(self._thread, _Interrupted)
            # Again, as Python drops an exception that strikes in a destructor.
            self._over.wait(AGAIN_SECONDS)

    def _end(self) -> None:
        with self._lock:
            if self._fired and self._thread is not None:
                _raise_in(self._thread, None)  # one that has not struck yet is taken back
            self._thread = None
        self._over.set()
        self._due.set()


def _raise_in(thread: int, exception: type[BaseException] | None) -> None:
    raised = ctypes.py_object(exception) if exception is not None else None
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread), raised)
