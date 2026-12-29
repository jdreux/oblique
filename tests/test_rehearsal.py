"""The logic of tools/rehearsal.py (Gate 4): what is judged, what is asked, what is written."""

from __future__ import annotations

import csv
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from oblique.control.client import Event
from oblique.control.protocol import METHODS
from oblique.core.errors import ObliqueError

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = ROOT / "docs" / "stage-checklist.md"


def _load_tool():
    spec = importlib.util.spec_from_file_location("rehearsal_tool", ROOT / "tools" / "rehearsal.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


rehearsal = _load_tool()
ITEMS = rehearsal.ITEMS
MANUAL = [item for item in ITEMS if not item.automatic]


def _samples(values: list[tuple[float, float | None, int | None]]):
    return [rehearsal.Sample(elapsed, rss, dropped) for elapsed, rss, dropped in values]


# -- Memory and drops -------------------------------------------------------------------------


def test_growth_of_a_long_run_starts_at_minute_five() -> None:
    samples = _samples([(0, 100.0, 0), (60, 500.0, 0), (300, 200.0, 0), (3600, 210.0, 0)])
    # The baseline is the sample at 300 s (200 MB), not the 60 s one: 210 is +5%.
    assert rehearsal.memory_growth(samples, duration_s=3600) == pytest.approx(5.0)


def test_growth_of_a_short_run_starts_at_thirty_seconds() -> None:
    samples = _samples([(0, 100.0, 0), (10, 900.0, 0), (30, 200.0, 0), (120, 204.0, 0)])
    assert rehearsal.memory_growth(samples, duration_s=120) == pytest.approx(2.0)


def test_growth_is_none_without_two_measured_samples() -> None:
    assert rehearsal.memory_growth(_samples([(0, None, 0), (10, 100.0, 0)]), duration_s=120) is None
    assert rehearsal.memory_growth(_samples([(0, 100.0, 0)]), duration_s=120) is None


def test_growth_is_none_when_the_baseline_is_the_last_sample() -> None:
    # The 30-second baseline is the last sample itself, so there is nothing to compare with.
    samples = _samples([(0, 100.0, 0), (40, 110.0, 0)])
    assert rehearsal.memory_growth(samples, duration_s=40) is None
    # Without a 30-second sample the first one is the baseline: 100 to 110 is +10%.
    short = _samples([(0, 100.0, 0), (5, 110.0, 0)])
    assert rehearsal.memory_growth(short, duration_s=5) == pytest.approx(10.0)


def test_dropped_frames_counts_the_rise_during_the_run() -> None:
    samples = _samples([(0, None, 3), (10, None, 3), (20, None, 5)])
    assert rehearsal.dropped_frames(samples) == 2
    assert rehearsal.dropped_frames(_samples([(0, None, None)])) is None


# -- Item 2: judged from the samples -----------------------------------------------------------


def _long(**overrides: Any):
    values: dict[str, Any] = {
        "samples": _samples([(0, 100.0, 0), (300, 100.0, 0), (3600, 101.0, 0)]),
        "duration_s": 3600.0,
        "size": (1920, 1080),
        "connected": True,
    }
    values.update(overrides)
    return values


def test_a_clean_hour_at_1080p_passes() -> None:
    result = rehearsal.judge_long_run(**_long())
    assert result.status == rehearsal.PASS
    assert result.item.number == 2


def test_a_dropped_frame_fails_the_run() -> None:
    samples = _samples([(0, 100.0, 0), (300, 100.0, 0), (3600, 100.0, 1)])
    result = rehearsal.judge_long_run(**_long(samples=samples))
    assert result.status == rehearsal.FAIL
    assert any("1 frames dropped" in line for line in result.evidence)


def test_memory_growth_of_five_percent_fails() -> None:
    samples = _samples([(0, 100.0, 0), (300, 100.0, 0), (3600, 105.0, 0)])
    result = rehearsal.judge_long_run(**_long(samples=samples))
    assert result.status == rehearsal.FAIL


def test_a_lost_connection_fails() -> None:
    assert rehearsal.judge_long_run(**_long(connected=False)).status == rehearsal.FAIL


def test_no_dropped_count_at_all_fails() -> None:
    samples = _samples([(0, 100.0, None), (300, 100.0, None)])
    assert rehearsal.judge_long_run(**_long(samples=samples)).status == rehearsal.FAIL


def test_a_short_run_is_not_the_gate_even_when_clean() -> None:
    samples = _samples([(0, 100.0, 0), (30, 100.0, 0), (120, 100.0, 0)])
    result = rehearsal.judge_long_run(samples=samples, duration_s=120.0, size=(1920, 1080), connected=True)
    assert result.status == rehearsal.NOT_RUN
    assert any("needs 60 min" in line for line in result.evidence)


def test_a_small_size_is_not_the_gate() -> None:
    result = rehearsal.judge_long_run(**_long(size=(320, 180)))
    assert result.status == rehearsal.NOT_RUN


def test_a_short_run_with_a_drop_still_fails() -> None:
    samples = _samples([(0, 100.0, 0), (30, 100.0, 0), (120, 100.0, 2)])
    result = rehearsal.judge_long_run(samples=samples, duration_s=120.0, size=(320, 180), connected=True)
    assert result.status == rehearsal.FAIL


# -- Manual items: never a pass unless a person typed y ---------------------------------------


@pytest.mark.parametrize(
    ("reply", "status"),
    [("y", "PASS"), ("Yes", "PASS"), ("n", "FAIL"), ("no", "FAIL"), ("s", "NOT RUN"), ("skip", "NOT RUN")],
)
def test_parse_answer(reply: str, status: str) -> None:
    assert rehearsal.parse_answer(reply) == status


def test_parse_answer_rejects_anything_else() -> None:
    assert rehearsal.parse_answer("") is None
    assert rehearsal.parse_answer("maybe") is None


def test_without_a_terminal_nothing_is_asked_and_nothing_passes() -> None:
    def never(prompt: str) -> str:
        raise AssertionError(f"read called with {prompt!r}")

    answers = rehearsal.ask_manual(MANUAL, interactive=False, read=never, write=lambda _: None)
    assert set(answers) == {item.number for item in MANUAL}
    assert all(answer.status == rehearsal.NOT_RUN for answer in answers.values())


def _replies(values: list[str]):
    queue = iter(values)

    def read(prompt: str) -> str:
        value = next(queue)  # running out is the EOFError a closed input gives
        if value is EOFError:
            raise EOFError
        return value

    return read


def test_typed_answers_are_recorded_with_their_notes() -> None:
    items = MANUAL[:3]
    replies = ["y", "", "n", "dropped the cable once", "maybe", "s", ""]
    answers = rehearsal.ask_manual(items, interactive=True, read=_replies(replies), write=lambda _: None)
    assert answers[items[0].number].status == rehearsal.PASS
    assert answers[items[1].number].status == rehearsal.FAIL
    assert answers[items[1].number].evidence == ["Answer: dropped the cable once"]
    assert answers[items[2].number].status == rehearsal.NOT_RUN


def test_input_ending_leaves_the_rest_not_run() -> None:
    items = MANUAL[:3]
    answers = rehearsal.ask_manual(items, interactive=True, read=_replies(["y", "", EOFError]), write=lambda _: None)
    assert answers[items[0].number].status == rehearsal.PASS
    assert answers[items[1].number].status == rehearsal.NOT_RUN
    assert answers[items[2].number].status == rehearsal.NOT_RUN


# -- Recording: the calls, the rows and the events --------------------------------------------


class FakeClient:
    def __init__(self, stats: list[Any], events: list[Event] | None = None) -> None:
        self.stats = list(stats)
        self.pending = list(events or [])
        self.calls: list[str] = []

    def call(self, method: str, /, **params: Any) -> Any:
        self.calls.append(method)
        value = self.stats.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    def events(self, timeout: float | None = None):
        while self.pending:
            yield self.pending.pop(0)


def _stats(dropped: int = 0, state: str = "ok") -> dict[str, Any]:
    return {
        "telemetry": {"frame": 1, "t": 0.5, "fps": 60.0, "dropped": dropped, "memory_peak_mb": 180.0},
        "frame": None,
        "audio": {"state": state, "live": False, "av_offset_ms": 0.0, "source": "test:groove"},
    }


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_recorder_samples_every_interval_and_writes_a_row_each(tmp_path: Path) -> None:
    clock = Clock()
    client = FakeClient([_stats() for _ in range(4)])
    path = tmp_path / "samples.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rehearsal.COLUMNS)
        writer.writeheader()
        recorder = rehearsal.Recorder(client, 42, writer, rss=lambda pid: 150.0)
        recorder.run(30.0, interval=10.0, clock=clock, sleep=clock.sleep)
    assert client.calls == ["stats.get"] * 4  # at 0, 10, 20 and 30 s
    assert [sample.elapsed for sample in recorder.samples] == [0.0, 10.0, 20.0, 30.0]
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) == 4
    assert rows[0]["rss_mb"] == "150.0"
    assert rows[0]["audio_state"] == "ok"
    assert set(rows[0]) == set(rehearsal.COLUMNS)


def test_a_lost_show_ends_the_recording_with_its_reason() -> None:
    clock = Clock()
    lost = ObliqueError("SESSION_LOST", "gone", "")
    client = FakeClient([_stats(), lost])
    recorder = rehearsal.Recorder(client, None)
    recorder.run(60.0, interval=10.0, clock=clock, sleep=clock.sleep)
    assert recorder.connected is False
    assert recorder.stop_reason == "stats.get failed at 10 s: SESSION_LOST"
    assert len(recorder.samples) == 1


def test_error_and_status_events_are_counted_while_sampling() -> None:
    events = [
        Event("error", {"code": "PATCH_TICK_FAILED"}),
        Event("status", {"reload": {"state": "failed", "ms": None}}),
        Event("status", {"reload": {"state": "ok", "ms": 40.0}}),
        Event("status", {"audio": {"state": "lost"}}),
        Event("status", {"display": {"display": "lost"}}),
    ]
    client = FakeClient([_stats()], events)
    recorder = rehearsal.Recorder(client, None)
    recorder.sample(0.0)
    assert recorder.errors == 1
    assert recorder.reloads == {"ok": 1, "failed": 1}
    assert recorder.rows[0]["errors_seen"] == 1
    assert any(change.startswith("audio") for change in recorder.changes)


def test_row_from_stats_keeps_the_columns_in_order() -> None:
    row = rehearsal.row_from_stats(_stats(dropped=3), elapsed=12.345, rss_mb=None, errors=2)
    assert list(row) == list(rehearsal.COLUMNS)
    assert row["elapsed_s"] == 12.35
    assert row["rss_mb"] is None
    assert row["dropped"] == 3


def test_rss_of_this_process_is_positive_and_a_missing_one_is_none() -> None:
    pytest.importorskip("psutil")
    assert rehearsal.rss_mb(os.getpid()) > 0
    assert rehearsal.rss_mb(2**22 + 7) is None


# -- The results file --------------------------------------------------------------------------


def _results(answers: dict[int, Any], samples, size=(320, 180), duration=120.0):
    recorder = rehearsal.Recorder(FakeClient([]), None)
    recorder.samples = samples
    recorder.connected = True
    facts = {"midi": {"mappings": []}, "presets": [], "scenes": []}
    return rehearsal.build_results(recorder, duration_s=duration, size=size, facts=facts, answers=answers)


def test_results_carry_one_row_per_item_and_no_fake_pass() -> None:
    samples = _samples([(0, 100.0, 0), (30, 100.0, 0), (120, 100.0, 0)])
    answers = rehearsal.ask_manual(MANUAL, interactive=False, write=lambda _: None)
    results = _results(answers, samples)
    assert [result.item.number for result in results] == list(range(1, 11))
    assert results[1].status == rehearsal.NOT_RUN  # the two-minute run
    assert all(result.status == rehearsal.NOT_RUN for result in results if result.item.number != 2)
    text = rehearsal.render_results(
        results,
        facts={},
        started="2026-12-29T10:00:00",
        duration_s=120.0,
        interactive=False,
        csv_path=Path("/tmp/samples.csv"),
        hello={"pid": 9, "patch": "p", "size": [320, 180], "fps": 60.0},
        stop_reason=None,
    )
    assert "Gate 4 is not passed" in text
    assert "**Gate 4 passes" not in text
    assert text.count("| NOT RUN |") == 10  # item 2 is not the gate in a short run
    assert "not asked, stdin is not a terminal" in text


def test_a_failure_names_its_owner() -> None:
    samples = _samples([(0, 100.0, 0), (300, 100.0, 0), (3600, 100.0, 5)])
    results = _results(rehearsal.ask_manual(MANUAL, interactive=False, write=lambda _: None), samples)
    text = rehearsal.render_results(
        results,
        facts={},
        started="t",
        duration_s=3600.0,
        interactive=False,
        csv_path=Path("x.csv"),
        hello={"size": [1920, 1080]},
        stop_reason=None,
    )
    assert "Gate 4 fails" in text
    assert "| 2 | 60 minutes at 1080p" in text and "| FAIL |" in text


def test_a_run_that_passes_everything_passes_the_gate() -> None:
    answers = {item.number: rehearsal.Result(item, rehearsal.PASS, []) for item in MANUAL}
    samples = _samples([(0, 100.0, 0), (300, 100.0, 0), (3600, 100.0, 0)])
    results = _results(answers, samples, size=(1920, 1080), duration=3600.0)
    assert all(result.status == rehearsal.PASS for result in results)
    text = rehearsal.render_results(
        results,
        facts={},
        started="t",
        duration_s=3600.0,
        interactive=True,
        csv_path=Path("x.csv"),
        hello={"size": [1920, 1080]},
        stop_reason=None,
    )
    assert "**Gate 4 passes:** all ten items pass." in text


def test_arguments_reject_a_zero_length_run() -> None:
    with pytest.raises(SystemExit):
        rehearsal.parse_args(["--minutes", "0"])
    assert rehearsal.parse_args(["--session", "42", "--minutes", "2"]).minutes == 2.0


# -- The checklist and the script say the same things ----------------------------------------


def test_the_checklist_has_one_heading_per_item_in_order() -> None:
    headings = re.findall(r"^### (\d+)\. (.+)$", CHECKLIST.read_text(encoding="utf-8"), re.MULTILINE)
    assert [(int(number), title) for number, title in headings] == [(item.number, item.title) for item in ITEMS]


def test_every_control_method_the_checklist_names_exists() -> None:
    text = CHECKLIST.read_text(encoding="utf-8")
    named = set(re.findall(r"oblique ctl ([a-z][a-z.]*[a-z])", text))
    assert named, "the checklist should show oblique ctl commands"
    assert named <= set(METHODS), f"not protocol methods: {sorted(named - set(METHODS))}"


def test_the_checklist_names_the_script_and_its_results_file() -> None:
    text = CHECKLIST.read_text(encoding="utf-8")
    assert "tools/rehearsal.py --session" in text
    assert "docs/gates/gate4.md" in text
