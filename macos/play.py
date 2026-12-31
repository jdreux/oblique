"""Run ``oblique path`` for Oblique.app, and end the show like Ctrl-C does when standard input closes.

That happens when the app stops the show, and also when the app itself is gone, so no show outlives it.
"""

import os
import signal
import sys
import threading
import time

_PATIENCE_S = 5.0


def _stop_with_app() -> None:
    while os.read(0, 1024):
        pass
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(_PATIENCE_S)
    os._exit(1)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)  # it may have been ignored by what started this
    threading.Thread(target=_stop_with_app, daemon=True).start()
    try:
        from oblique.cli import main

        status = main(["path", "--no-browser", *sys.argv[1:]])
    except KeyboardInterrupt:  # while it was still loading
        status = 0
    sys.exit(status)
