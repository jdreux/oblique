"""Waiting for what another thread or process does, however busy the machine is."""

import time
from collections.abc import Callable


def wait_until(ready: Callable[[], object], seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < deadline, f"it did not happen within {seconds:g} s"
        time.sleep(0.002)
