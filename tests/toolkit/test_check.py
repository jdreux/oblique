"""``check_patch``: each broken patch in ``tests/check_fixtures/`` gives its one code."""

import json
from pathlib import Path

import pytest

from oblique import cli
from oblique.core import renderer
from oblique.core.errors import ObliqueError, collect_warnings
from oblique.core.logger import add_log_sink, remove_log_sink
from oblique.toolkit import check, check_patch
from tests.conftest import create_gpu_context
from tests.utils.suites import core_only

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/check_fixtures"
REFERENCES = sorted(path for path in (ROOT / "tests/reference_patches").glob("ref_*.py") if path.stem != "ref_faulty")
CORE = {"ref_click", "ref_feedback"}  # the other references are for the extended suite
SMALL = {"width": 160, "height": 90, "duration": 2.0}
ERRORS = {
    "frame_blank",
    "frame_nan",
    "patch_factory_failed",
    "patch_tick_failed",
    "shader_compile",
    "uniform_missing",
}
WARNINGS = {
    "double_finish",
    "flash_rate",
    "frame_saturated",
    "not_audio_reactive",
    "not_finished",
    "slow",
    "static",
    "texture_memory",
    "uniform_extra",
}


@pytest.fixture(scope="module")
def require_gpu() -> None:
    create_gpu_context().release()


def codes(report) -> list[str]:
    return [finding.code for finding in report.findings]


@pytest.mark.parametrize("name", sorted(ERRORS | WARNINGS))
def test_a_broken_patch_gives_exactly_its_code(name, require_gpu, monkeypatch):
    if name == "slow":  # skipped on a software renderer, and this one is slow anywhere
        monkeypatch.setattr(check, "_is_software", lambda gl_renderer: False)
        monkeypatch.setattr(check, "TIMED_FRAMES", 5)
    else:
        monkeypatch.setattr(check, "SLOW_MS", float("inf"))  # a busy GPU must not add a finding

    report = check_patch(patch=str(FIXTURES / f"{name}.py"), **SMALL)

    assert codes(report) == [name.upper()]
    assert report.status == ("fail" if name in ERRORS else "warn")
    assert report.exit_code == (1 if name in ERRORS else 0)
    assert report.findings[0].severity == ("error" if name in ERRORS else "warn")
    assert report.findings[0].message and report.findings[0].hint


def test_every_fixture_is_tested():
    helpers = {"__init__", "common", "ugly"}  # ugly is for test_critique.py
    assert {path.stem for path in FIXTURES.glob("*.py")} - helpers == ERRORS | WARNINGS


@pytest.mark.parametrize(
    ("name", "file", "line"),
    [("patch_tick_failed", "patch_tick_failed.py", 12), ("shader_compile", "shader_compile.frag", 5)],
)
def test_an_error_names_the_file_and_line(name, file, line, require_gpu):
    finding = check_patch(patch=str(FIXTURES / f"{name}.py"), **SMALL).findings[0]

    assert (finding.file, finding.line) == (str(FIXTURES / file), line)


def test_strict_turns_warnings_into_a_failure(require_gpu):
    report = check_patch(patch=str(FIXTURES / "uniform_extra.py"), strict=True, **SMALL)

    assert (report.status, report.findings[0].severity) == ("fail", "warn")


@pytest.mark.parametrize(
    "patch",
    core_only(
        [*map(str, REFERENCES), "projects.umbra.patch"], *(str(path) for path in REFERENCES if path.stem in CORE)
    ),
    ids=lambda p: Path(p).stem,
)
def test_reference_patches_have_no_errors(patch, require_gpu):
    report = check_patch(patch=patch)

    assert report.status in ("pass", "warn"), report.findings
    assert report.stats.modules and report.stats.passes and report.stats.texture_bytes


def test_the_check_keeps_its_warnings_and_debug_mode_to_itself(require_gpu):
    with collect_warnings() as outer:
        report = check_patch(patch=str(FIXTURES / "uniform_missing.py"), **SMALL)

    assert report.findings and not outer and not renderer.debug_mode()


def test_uniform_mismatches_are_reported_and_not_logged(require_gpu):
    logged: list[str] = []

    def sink(level: str, message: str) -> None:
        logged.append(message)

    add_log_sink(sink)
    try:
        report = check_patch(patch=str(FIXTURES / "uniform_extra.py"), **SMALL)
    finally:
        remove_log_sink(sink)
    assert "UNIFORM_EXTRA" in [finding.code for finding in report.findings]
    assert not [message for message in logged if "UNIFORM_" in message]


def test_a_missing_patch_is_a_finding(require_gpu, tmp_path):
    report = check_patch(patch=str(tmp_path / "nothing.py"))

    assert codes(report) == ["PATCH_NOT_FOUND"] and report.status == "fail"


def test_bad_values_are_usage_errors():
    with pytest.raises(ObliqueError) as caught:
        check_patch(patch="x.py", duration=0.0)
    assert caught.value.code == "USAGE_ERROR"


@pytest.mark.parametrize(
    ("values", "swings"),
    [([0.1] * 10, 0), ([0.1, 0.5, 0.1, 0.5], 3), ([0.1, 0.25, 0.4, 0.25, 0.1], 2), ([0.1, 0.25] * 5, 0)],
)
def test_swings_are_rises_and_falls_of_more_than_the_limit(values, swings):
    assert check.most_swings(values, 30) == swings


def test_the_command_exits_1_with_its_report(require_gpu, capsys):
    status = cli.main(["check", str(FIXTURES / "uniform_missing.py"), "--duration", "1", "--json"])
    envelope = json.loads(capsys.readouterr().out)

    assert status == 1 and envelope["ok"] is True and envelope["warnings"] == []
    assert envelope["result"]["status"] == "fail"
    assert envelope["result"]["findings"][0]["code"] == "UNIFORM_MISSING"
