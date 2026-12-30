#!/usr/bin/env python
"""Build the wheel, install it in a fresh environment and use it from an empty folder.

An editable install reads everything from the checkout, so it cannot show that a wheel lacks a file.
Prints one PASS or FAIL line per check and exits 1 if any fails. It needs the network, for pip.

    python tools/wheel_smoke.py [--python python3.11]
"""

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ("projects.demo.demo_audio_file", "projects.umbra.patch", "projects.studies.signal")
# LYGIA also ships sources in other shading languages and its own tooling, which Oblique never reads.
LYGIA = "oblique/external/lygia/"

# Runs inside the fresh environment: what the package reads at run time without a command that shows it.
INSIDE = """
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import oblique
assert "site-packages" in oblique.__file__, oblique.__file__

from oblique.core.paths import resolve_asset_path
from oblique.core.registry import discover_modules
from oblique.mcp_server import _RESOURCES, build_server
from oblique.toolkit.critique import read_rubric
from oblique.toolkit.modules import describe_module

assert len(read_rubric()) > 500
with ThreadPoolExecutor(1) as worker:
    server = build_server(Path.cwd(), worker)
    for uri in _RESOURCES:
        assert asyncio.run(server.read_resource(uri)), uri
assert describe_module(module_name="CircleEcho").preview, "no preview picture"
assert len(discover_modules()) > 20
"""


def run(*command: str | Path, cwd: Path) -> str:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run([str(part) for part in command], cwd=cwd, env=env, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{' '.join(map(str, command))[:120]}\n{(done.stdout + done.stderr)[-1500:]}")
    return done.stdout


def missing_files(wheel: Path) -> list[str]:
    """The tracked files of the packages that the wheel does not hold."""
    tracked = run("git", "ls-files", "oblique", "projects", cwd=ROOT).splitlines()
    held = set(zipfile.ZipFile(wheel).namelist())
    needed = [name for name in tracked if not name.startswith(LYGIA) or name.endswith((".glsl", ".frag", ".vert"))]
    return [name for name in needed if name not in held]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python", default=sys.executable, help="interpreter to install into")
    python = parser.parse_args().python
    failed = False

    def check(name: str, action: Callable[[], object]) -> None:
        nonlocal failed
        try:
            action()
        except (RuntimeError, AssertionError) as exc:
            failed = True
            print(f"FAIL  {name}\n{exc}")
        else:
            print(f"PASS  {name}")

    with tempfile.TemporaryDirectory(prefix="oblique-wheel-") as scratch:
        folder = Path(scratch)
        empty, venv = folder / "empty", folder / "venv"
        empty.mkdir()
        run(python, "-m", "venv", venv, cwd=folder)
        inside = venv / "bin" / "python"
        run(inside, "-m", "pip", "install", "-q", "build", cwd=folder)
        # Through the sdist, as a release is built, so that MANIFEST.in is tested too.
        run(inside, "-m", "build", "--outdir", folder / "dist", ROOT, cwd=folder)
        wheel = next((folder / "dist").glob("*.whl"))
        run(inside, "-m", "pip", "install", "-q", f"{wheel}[mcp]", cwd=folder)

        def complete() -> None:
            missing = missing_files(wheel)
            assert not missing, "\n".join(missing[:20])

        def render(patch: str) -> None:
            run(venv / "bin" / "oblique", "render", patch, "--t", "1", "--output", empty / "frame.png", cwd=empty)

        check("the wheel holds every tracked file of its packages", complete)
        check("guide, catalogue, rubric and previews are found", lambda: run(inside, "-c", INSIDE, cwd=empty))
        for patch in PATCHES:
            check(f"{patch} renders", lambda patch=patch: render(patch))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
