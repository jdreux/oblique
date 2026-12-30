"""``macos/play.py``, which runs a show for Oblique.app."""

import os
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = "tests/reference_patches/ref_chain.py"


def test_the_show_ends_when_the_app_is_gone():
    run_dir = Path(tempfile.mkdtemp(dir="/tmp"))  # the path of a socket must be short
    ignored = signal.signal(signal.SIGINT, signal.SIG_IGN)  # as in a job that a shell runs in the background
    try:
        show = subprocess.Popen(
            [sys.executable, "macos/play.py", PATCH, "--audio", "test:silence", "--width", "64", "--height", "36"],
            cwd=ROOT,
            env={**os.environ, "OBLIQUE_RUN_DIR": str(run_dir)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
    finally:
        signal.signal(signal.SIGINT, ignored)
    overdue = threading.Timer(60, show.kill)
    overdue.start()
    try:
        assert any("http://127.0.0.1:" in line for line in show.stdout)
        show.stdin.close()
        assert show.wait() == 0
    finally:
        overdue.cancel()
        show.kill()
        show.stdout.close()
    run_dir.rmdir()  # empty: its socket and keys are gone
