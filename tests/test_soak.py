"""``tools/soak.py``: its rules on made-up samples, the repeating audio, and a short run of it."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tests.utils.stubs import load_module

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def soak():
    return load_module("soak", ROOT / "tools" / "soak.py")


def _samples(soak, rss_mb, targets=None) -> list:
    """One sample every 10 s, from 10 s."""
    targets = targets or [10] * len(rss_mb)
    return [
        soak.Sample(10.0 * (i + 1), int(mb * 1e6), alive, 0, 0, 0, 0.0, 0.0, 0, 0, 0)
        for i, (mb, alive) in enumerate(zip(rss_mb, targets, strict=True))
    ]


def _failed(soak, samples, seconds=60.0, errors=0, touches=None, ok=0, failed=0) -> set[str]:
    return {name for name, rule in soak.judge(samples, seconds, errors, touches, ok, failed).items() if not rule.passed}


def test_noise_and_warm_up_pass_and_a_leak_fails(soak) -> None:
    assert _failed(soak, _samples(soak, [80, 150, 200, 203, 198, 206])) == set()  # +3% from 30 s
    assert _failed(soak, _samples(soak, [200, 200, 200, 204, 208, 212])) == {"memory"}  # +6%


def test_a_long_run_is_judged_from_minute_5(soak) -> None:
    warming = list(np.linspace(100, 200, 30))  # up to 300 s
    assert _failed(soak, _samples(soak, warming + [205.0] * 30), seconds=600.0) == set()
    assert _failed(soak, _samples(soak, warming + list(np.linspace(201, 215, 30))), seconds=600.0) == {"memory"}


def test_targets_may_drop_and_return_but_not_grow_after_the_first_minute(soak) -> None:
    rss = [100] * 12
    assert _failed(soak, _samples(soak, rss, [8, 12, 12, 10, 10, 10, 9, 9, 12, 9, 9, 9]), seconds=120.0) == set()
    assert _failed(soak, _samples(soak, rss, [8, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 11]), seconds=120.0) == {
        "targets"
    }
    # In the first minute it may still grow; in a run of one minute, in the first 30 seconds.
    assert _failed(soak, _samples(soak, rss, [8, 8, 8, 8, 8, 10, 10, 10, 10, 10, 10, 10]), seconds=120.0) == set()
    assert _failed(soak, _samples(soak, rss[:6], [8, 8, 8, 8, 8, 10])) == {"targets"}


def test_errors_missing_reloads_and_a_run_without_samples_fail(soak) -> None:
    quiet = _samples(soak, [100] * 6)
    assert _failed(soak, quiet, errors=1) == {"errors"}
    assert _failed(soak, quiet, touches=11, ok=11) == set()
    for touches, ok, failed in ((0, 0, 0), (11, 10, 0), (11, 11, 1)):
        assert _failed(soak, quiet, touches=touches, ok=ok, failed=failed) == {"reloads"}
    assert _failed(soak, quiet[:3]) == {"memory", "targets"}  # nothing after the baseline


def test_a_looped_file_starts_over_and_is_silent_before_zero_and_past_the_head(soak) -> None:
    data = np.arange(1, 6, dtype=np.float32)[:, None]
    timeline = soak.LoopedTimeline(data, 10)
    timeline.advance(12)
    assert timeline.read_samples(-2, 14)[:, 0].tolist() == [0, 0, 1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 2, 0, 0]


def _paced(soak, *stretches) -> object:
    """The pacing rule on stretches of (frames a second, p99)."""
    samples = [
        soak.Sample(10.0 * (i + 1), 1, 1, 0, 0, 0, 0.0, 0.0, 0, 0, 0, fps=fps, p99_ms=p99)
        for i, (fps, p99) in enumerate(stretches)
    ]
    return soak.judge(samples, 60.0, 0, None, 0, 0, paced=True)["pacing"]


def test_uneven_frames_fail_the_pacing_rule_but_not_those_of_the_start(soak) -> None:
    good = (59.9, 19.0)
    assert _paced(soak, (30.0, 90.0), good, good).passed
    slow = _paced(soak, good, good, (58.9, 19.0), good)
    assert not slow.passed and "1 of 3 stretches uneven, ending at 30 s" in slow.detail
    assert not _paced(soak, good, good, (59.9, 25.0)).passed
    assert not _paced(soak, good).passed  # nothing to judge
    assert "pacing" not in soak.judge(_samples(soak, [100] * 6), 60.0, 0, None, 0, 0)


def test_a_soak_with_the_window_hidden_does_not_count(soak) -> None:
    def rule(covered: int) -> object:
        samples = [
            soak.Sample(10.0 * i, 1, 1, 0, 0, 600 * i, 0.0, 0.0, 0, 0, 0, fps=60.0, p99_ms=17.0, covered=covered)
            for i in (1, 2, 3)
        ]
        return soak.judge(samples, 60.0, 0, None, 0, 0, paced=True)["pacing"]

    assert rule(0).passed and rule(5).passed
    assert not rule(600).passed and "does not count" in rule(600).detail


def test_the_mac_soak_of_gate_3_would_have_failed_on_its_pacing(soak) -> None:
    with (ROOT / "docs" / "gates" / "gate3-mac" / "samples.csv").open() as file:
        rows = [
            (float(row["seconds"]), int(row["frames"]), float(row["interval_p99_ms"])) for row in csv.DictReader(file)
        ]
    rates = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(rows, rows[1:])]
    rule = _paced(soak, (60.0, 17.0), *((rate, row[2]) for rate, row in zip(rates, rows[1:])))
    assert not rule.passed and "slowest stretch 33.5 fps" in rule.detail and "worst p99 36.7 ms" in rule.detail


@pytest.mark.extended
def test_a_minute_of_reloads_neither_leaks_nor_fails(gpu, tmp_path) -> None:
    patch = tmp_path / "patch.py"  # Umbra: feedback and audio. A copy, as the soak touches its file.
    patch.write_bytes((ROOT / "projects" / "umbra" / "patch.py").read_bytes())
    source, stamp = patch.read_bytes(), patch.stat().st_mtime_ns
    command = [sys.executable, str(ROOT / "tools" / "soak.py"), "--patch", str(patch), "--headless"]
    command += ["--minutes", "1", "--size", "320x180", "--reload-every", "5", "--output", str(tmp_path / "out")]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    run = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=180)

    assert run.returncode == 0, run.stdout + run.stderr
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert summary["pass"] and summary["frames"] > 120
    assert (summary["last_sample"]["reloads_ok"], summary["last_sample"]["reloads_failed"]) == (11, 0)
    assert len((tmp_path / "out" / "samples.csv").read_text().splitlines()) == 7  # a header and 10 to 60 s
    assert patch.read_bytes() == source and patch.stat().st_mtime_ns > stamp
