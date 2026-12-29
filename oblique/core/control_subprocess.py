"""Start the panel of ``oblique live`` in a process of its own.

Uses ``subprocess.Popen`` with a dedicated entry point, to avoid re-importing ``__main__`` (the
``spawn`` problem on Python 3.13) and ``fork`` with loaded ObjC libs on macOS. The panel reaches the
show over its control socket, like any other client.

Crash log: ~/.oblique_tui_crash.log
"""

from __future__ import annotations

import os
import subprocess
import sys

CRASH_LOG = os.path.expanduser("~/.oblique_tui_crash.log")

_TERMINAL_RESET = (
    "\033[?1049l"  # exit alternate screen buffer
    "\033[?1000l"  # disable mouse click tracking
    "\033[?1002l"  # disable mouse drag tracking
    "\033[?1003l"  # disable mouse any-event tracking
    "\033[?1006l"  # disable SGR mouse mode
    "\033[?1015l"  # disable urxvt mouse mode
    "\033[?25h"  # show cursor
    "\033[0m"  # reset all attributes
)


def _resolve_tty_path() -> str:
    """Resolve the real tty device path (e.g. /dev/ttys003).

    The subprocess has no controlling terminal (stdin/stdout/stderr are
    DEVNULL/PIPE), so ``/dev/tty`` won't work there.  We must resolve the
    actual device path (e.g. ``/dev/ttys003``) in the parent and pass it.
    """
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "fileno"):
                return os.ttyname(stream.fileno())
        except (OSError, ValueError, AttributeError):
            continue

    # Last resort: open /dev/tty (works in parent), get its real path
    try:
        fd = os.open("/dev/tty", os.O_RDONLY)
        try:
            return os.ttyname(fd)
        finally:
            os.close(fd)
    except OSError:
        pass

    return "/dev/tty"


def spawn_panel(show_pid: int) -> subprocess.Popen:
    """Start the panel on this terminal for the show of process *show_pid*, which starts it.

    It waits for the show's socket, and leaves when that process is gone.
    """
    return subprocess.Popen(
        [sys.executable, "-m", "oblique.core.control_tui_main", _resolve_tty_path(), str(show_pid)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
