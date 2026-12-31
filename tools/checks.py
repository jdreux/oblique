#!/usr/bin/env python3
"""The checks to run before a commit or a merge: lint, format and the core tests, over several processes.

    python tools/checks.py              # core: before every commit and merge
    python tools/checks.py --extended   # core and extended: before a major release

Run it with the interpreter of the project's virtual environment. It exits 1 if anything fails, and keeps
the log of each part in the folder that it names.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES_PER_PART = 4
NO_TESTS = 5  # pytest's exit code when it selects none, as in a file whose tests are all extended

# The longest, which start first, each in a part of its own. More than one ``-k`` splits a file.
LONG: dict[str, tuple[str, ...]] = {
    "tests/toolkit/test_check.py": (
        "ref_flow or ref_shared or ref_chain or ref_shapes",
        "ref_palette or umbra or ref_generative or ref_symmetry",
        "ref_nested or ref_echo or ref_displace or ref_finish",
    ),
    "tests/test_determinism.py": ("30_and_60",),
    "tests/toolkit/test_catalog.py": (),
    "tests/modules/test_audit_audio_reactive.py": (),
    "tests/modules/test_flow_field.py": (),
    "tests/test_soak.py": (),
    "tests/modules/test_library_audit.py": (),
    "tests/modules/test_blocks.py": (),
    "tests/test_cookbook.py": (),
    "tests/test_studies.py": (),
    "tests/toolkit/test_mcp.py": (),
    "tests/test_triptych.py": (),
    "tests/test_golden.py": (),
    "tests/toolkit/test_mcp_live.py": (),
    "tests/toolkit/test_toolkit_tools.py": (),
}
# These run last, one at a time. The first writes a module into the real tree for a moment, which others would
# find. The second compares two ways of timing the graphics card, which differ more while others use it.
ALONE = {
    "tests/toolkit/test_scaffold.py": "generated_module",
    "tests/test_profiler.py": "the_passes_add_up",
}


def parts() -> list[list[str]]:
    """The arguments of each parallel pytest process. With ``ALONE`` they select every test once."""
    found = sorted(str(path.relative_to(ROOT)) for path in (ROOT / "tests").rglob("test_*.py"))
    jobs = [[name, "-k", f"not {alone}"] for name, alone in ALONE.items()]
    for name, splits in LONG.items():
        if name not in found:
            continue
        jobs += [[name, "-k", split] for split in splits]
        jobs.append([name, "-k", " and ".join(f"not ({split})" for split in splits)] if splits else [name])
    rest = [name for name in found if name not in LONG and name not in ALONE]
    return jobs + [rest[i : i + FILES_PER_PART] for i in range(0, len(rest), FILES_PER_PART)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--extended", action="store_true", help="the extended tests too, for a major release")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="processes (default %(default)s)")
    options = parser.parse_args()

    began = time.monotonic()
    logs = Path(tempfile.mkdtemp(prefix="oblique-checks-"))
    env = {**os.environ, "PYTHONPATH": str(ROOT), "OBLIQUE_REQUIRE_GPU": "1"}
    if sys.platform.startswith("linux"):  # containers have no graphics card: one thread for each process
        env = {"LIBGL_ALWAYS_SOFTWARE": "1", "LP_NUM_THREADS": "1", **env}
    pytest = ["pytest", "-q", "-p", "no:cacheprovider", *(["--extended"] if options.extended else [])]
    counts: Counter[str] = Counter()
    failed: list[str] = []

    def run(number: int, arguments: list[str]) -> None:
        log = logs / f"{number:02}.log"
        with log.open("w", encoding="utf-8") as out:
            command = [sys.executable, "-m", *arguments]
            code = subprocess.run(command, cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT).returncode
        text = log.read_text(encoding="utf-8", errors="replace")
        if arguments[0] == "pytest":
            last = text.rstrip().rsplit("\n", 1)[-1]
            counts.update({kind: int(n) for n, kind in re.findall(r"(\d+) (\w+)", last)})
            code = 0 if code == NO_TESTS else code
        if code:
            faults = re.findall(r"^(?:FAILED|ERROR) .*", text, re.MULTILINE) or [f"exit code {code}"]
            failed.append(f"{' '.join(arguments)}\n  log: {log}\n  " + "\n  ".join(faults))

    jobs = [["ruff", "check", "."], ["ruff", "format", "--check", "."], *(pytest + part for part in parts())]
    with ThreadPoolExecutor(options.jobs) as pool:
        list(pool.map(run, range(len(jobs)), jobs))
    for number, (name, alone) in enumerate(ALONE.items(), len(jobs)):
        run(number, [*pytest, name, "-k", alone])

    for fault in failed:
        print(f"FAIL {fault}")
    tests = ", ".join(
        f"{counts[kind]} {kind}"
        for kind in ("passed", "failed", "error", "errors", "skipped", "xfailed")
        if counts[kind]
    )
    suite = "core and extended" if options.extended else "core"
    print(f"{'FAIL' if failed else 'PASS'}  lint, format and {suite} tests: {tests}; {time.monotonic() - began:.0f} s")
    print(f"logs: {logs}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
