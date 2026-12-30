"""The eval suite's runner and agreement report, with a fake agent and fake rendering."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from evals import agreement, run, stub_agent
from oblique.toolkit.critique import CRITERIA

BRIEFS = run.load_briefs()


def _verdict(score: int = 4, overall: str = "Fine.") -> dict:
    return {"scores": dict.fromkeys(CRITERIA, score), "overall": overall, "top_fixes": []}


def _packet(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    images = [out / name for name in ("sheet.png", "burst_0.png", "burst_1.png")]
    for image in images:
        image.write_bytes(b"png")
    return {
        "patch": "p",
        "patch_hash": "h",
        "audio": "test:groove",
        "start": 0.0,
        "duration": 4.0,
        "values": {},
        "sheet_path": str(images[0]),
        "burst_paths": [str(images[1]), str(images[2])],
        "packet_path": str(out / "packet.json"),
        "hard_checks": [{"code": "TRUE_BLACK", "status": "fail"}],
        "metrics": {},
        "rubric": "Score it.",
        "verdict_schema": {},
    }


class FakeTools:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.broken = ""  # a slug whose critique raises

    def check(self, workdir, patch, audio, log):
        self.calls.append(("check", workdir.name))
        return {"status": "warn", "findings": [{"code": "UNIFORM_EXTRA"}]}

    def critique(self, workdir, patch, audio, out, log):
        self.calls.append(("critique", workdir.name))
        if self.broken and self.broken in patch:
            raise RuntimeError("no GPU today")
        return _packet(out)

    def video(self, workdir, patch, audio, out, log):
        self.calls.append(("video", workdir.name))
        out.write_bytes(b"mp4")


@pytest.fixture
def suite(tmp_path):
    repo = tmp_path / "repo"
    for folder in ("evals/results", "docs/gates", "oblique"):
        (repo / folder).mkdir(parents=True)
    (repo / "evals" / "README.md").write_text("Five steps.\n")
    (repo / "evals" / "results" / "old.md").write_text("scores of others\n")
    (repo / "docs" / "gates" / "gate5.md").write_text("results\n")
    (repo / "oblique" / "core.py").write_text("# library\n")

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "a@b")
    git("config", "user.name", "a")
    git("add", "-A")
    git("commit", "-qm", "start")
    return run.Suite(tmp_path / "results", repo=repo, work_dir=tmp_path / "work")


def _agent(code: str) -> str:
    """A command template whose agent runs *code* in the worktree; argv[1] is the patch folder's name."""
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(code)} {{name}}"


WRITES = "import pathlib,sys; d=pathlib.Path('projects/eval_'+sys.argv[1]); d.mkdir(parents=True,exist_ok=True)\n"
GOOD_AGENT = _agent(WRITES + "(d/'patch.py').write_text('# patch')")


def _go(suite, briefs, tools, judge, agent=GOOD_AGENT, **options):
    for brief in briefs:
        suite.prepare(brief)
        suite.agent(brief, agent, 1)
        suite.score(brief, tools, judge, **options)
    return suite.report().read_text()


def _drop(suite, brief, *verdicts):
    for i, verdict in enumerate(verdicts):
        (suite.folder(brief) / "verdicts" / f"judge{i}.json").write_text(json.dumps(verdict))


def test_the_ten_briefs_are_complete():
    assert len(BRIEFS) == 10
    assert len({b.slug for b in BRIEFS}) == 10
    assert {b.slug for b in BRIEFS} == set(stub_agent.CHOICES)
    for brief in BRIEFS:
        assert brief.text.startswith("# Brief: ")
        assert brief.audio == "none" or brief.audio.startswith("test:")


def test_placeholders_are_filled_into_single_arguments():
    nasty = 'a "quoted" $(rm -rf /); `id` {workdir} \'x'
    args = run.fill("agent -p {prompt} --rule 'Edit(./eval_{name}/**)' '{\"a\": 1}'", {"prompt": nasty, "name": "n"})
    assert args == ["agent", "-p", nasty, "--rule", "Edit(./eval_n/**)", '{"a": 1}']


def test_the_prompt_holds_the_brief_and_the_frame(tmp_path):
    brief = BRIEFS[0]
    prompt = run.build_prompt(brief, tmp_path, (run.BRIEFS / "_frame.md").read_text())
    assert brief.text.strip() in prompt and str(tmp_path) in prompt
    assert f"projects/eval_{brief.slug}/patch.py" in prompt and brief.audio in prompt
    assert "{" not in prompt and "PYTHONPATH" not in prompt
    by_hand = run.build_prompt(brief, tmp_path, (run.BRIEFS / "_frame.md").read_text(), by_hand=True)
    assert f"PYTHONPATH={tmp_path}" in by_hand
    assert BRIEFS[1].text.splitlines()[0] not in prompt


def test_a_worktree_holds_no_results_and_a_second_run_does_nothing(suite):
    tools, judge, briefs = FakeTools(), run.Judge("files"), BRIEFS[:2]
    report = _go(suite, briefs, tools, judge, video=True)
    workdir = suite.workdir(briefs[0])
    assert not (workdir / "evals").exists() and not (workdir / "docs" / "gates").exists()
    assert "awaiting verdict" in report and "files (verdict files" in report
    state = suite.state(briefs[0].name)
    assert state["agent"]["status"] == "ok" and state["violations"] == [] and state["other_changes"] == []
    first = list(tools.calls)
    for brief in briefs:
        _drop(suite, brief, _verdict(5), _verdict(4), _verdict(2))
    report = _go(suite, briefs, tools, judge, agent=_agent("raise SystemExit('run again')"), video=True)
    assert tools.calls == first  # nothing rendered twice, and the agent did not run again
    assert "**2 of 2**" in report and "| good |" in report
    assert suite.row(briefs[0].name)["verdict"]["scores"]["motion"] == 4  # the median
    # A resumed run reads its settings from disk.
    assert run.Suite(suite.out, repo=suite.repo).settings == suite.settings


def test_one_failing_brief_does_not_stop_the_others(suite):
    tools = FakeTools()
    empty, broken, fine = BRIEFS[:3]
    tools.broken = broken.slug
    agent = _agent(WRITES + f"sys.argv[1]=={empty.slug!r} or (d/'patch.py').write_text('# patch')")
    report = _go(suite, [empty, broken, fine], tools, run.Judge("files"), agent=agent)
    assert suite.row(empty.name)["failed"] == ["no patch"]
    assert "no GPU today" in report
    assert suite.row(fine.name)["packet"]
    tools.broken = ""
    suite.score(broken, tools, run.Judge("files"))  # only the step that failed is run again
    assert [step for step, name in tools.calls if name == broken.name] == ["check", "critique", "critique"]
    assert "errors" not in suite.state(broken.name)


def test_own_shaders_and_library_changes_fail_the_brief(suite):
    code = WRITES + "(d/'patch.py').write_text('# p'); (d/'x.frag').write_text(''); "
    code += "pathlib.Path('oblique/core.py').write_text('# changed')"
    report = _go(suite, BRIEFS[:1], FakeTools(), run.Judge("files"), agent=_agent(code))
    _drop(suite, BRIEFS[0], _verdict(5))
    suite.score(BRIEFS[0], FakeTools(), run.Judge("files"))
    row = suite.row(BRIEFS[0].name)
    assert row["failed"] == ["own shader: x.frag", "changed oblique/core.py"]
    assert row["rating"] == "excellent"
    report = suite.report().read_text()
    assert "**0 of 1**" in report and "failed: own shader" in report


def test_a_changed_patch_is_judged_again(suite):
    brief, tools, judge = BRIEFS[0], FakeTools(), run.Judge("files")
    _go(suite, [brief], tools, judge)
    _drop(suite, brief, _verdict())
    suite.score(brief, tools, judge)
    (suite.workdir(brief) / brief.patch_dir / "patch.py").write_text("# another")
    suite.score(brief, tools, judge)
    assert suite.row(brief.name)["verdict"] is None
    assert [step for step, _ in tools.calls].count("critique") == 2


def test_an_agent_that_runs_too_long_is_stopped(suite):
    brief = BRIEFS[0]
    suite.prepare(brief)
    suite.agent(brief, _agent("import time; time.sleep(60)"), 0.01)
    assert suite.state(brief.name)["agent"]["status"] == "timeout"


def test_a_command_judge_is_asked_three_times(suite):
    printed = f"print('Here: ' + {json.dumps(json.dumps(_verdict(3)))})"
    judge = run.Judge(f"{shlex.quote(sys.executable)} -c {shlex.quote(printed)} {{sheet}} {{out}}")
    report = _go(suite, BRIEFS[:1], FakeTools(), judge)
    assert suite.state(BRIEFS[0].name)["verdicts"] == 3
    assert "command (median of 3 runs)" in report and "not good" in report


def test_the_folder_for_julien_has_no_scores(suite):
    brief = BRIEFS[0]
    _go(suite, [brief], FakeTools(), run.Judge("files"), video=True)
    _drop(suite, brief, _verdict(5, overall="SECRET"))
    suite.score(brief, FakeTools(), run.Judge("files"))
    suite.report()
    target = suite.out / "for_julien"
    files = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
    names = ["brief.md", "burst_0.png", "burst_1.png", "preview.mp4", "sheet.png"]
    assert files == sorted(["README.md", "human_scores.csv", *(f"{brief.name}/{n}" for n in names)])
    assert (target / "human_scores.csv").read_text() == f"brief,{','.join(CRITERIA)}\n{brief.name},,,,,,\n"
    scores = (target / "human_scores.csv").read_text().replace(",,,,,,", ",1,2,3,4,5,1")
    (target / "human_scores.csv").write_text(scores)
    suite.prepare(BRIEFS[1])  # a brief added later gets a row, and the filled ones stay
    suite.report()
    assert (target / "human_scores.csv").read_text() == f"{scores}{BRIEFS[1].name},,,,,,\n"


def test_agreement(suite, capsys):
    tools, judge, briefs = FakeTools(), run.Judge("files"), BRIEFS[:3]
    agent = _agent(WRITES + f"sys.argv[1]=={briefs[2].slug!r} or (d/'patch.py').write_text('# patch')")
    _go(suite, briefs, tools, judge, agent=agent)
    with pytest.raises(agreement.AgreementError, match="no verdict yet"):
        agreement.compare(suite.out)
    for brief in briefs[:2]:
        _drop(suite, brief, _verdict(4))
        suite.score(brief, tools, judge)
    header = f"brief,{','.join(CRITERIA)}\n"
    scores = suite.out / "for_julien" / "human_scores.csv"
    scores.write_text(header + f"{briefs[0].name},4,4,4,4,4,4\n{briefs[1].name},4,4,4,,6,4\n")
    assert agreement.main([str(suite.out)]) == 2
    assert f"{briefs[1].name}: motion, music need a whole number" in capsys.readouterr().err
    scores.write_text(header + f"{briefs[0].name},4,4,4,4,4,4\n")
    with pytest.raises(agreement.AgreementError, match=f"{briefs[1].name}: no row"):
        agreement.compare(suite.out)
    # A mean of 4 with one criterion under 3 is not good, by the rubric's rule.
    scores.write_text(header + f"{briefs[0].name},4,4,4,4,4,4\n{briefs[1].name},5,5,5,2,5,5\n")
    result = agreement.compare(suite.out)
    assert result["agree"] == 1 and result["no_patch"] == [briefs[2].name]
    assert result["calls"] == {briefs[0].name: (True, True), briefs[1].name: (False, True)}
    assert agreement.main([str(suite.out)]) == 0
    assert "Same call on 1 of 2 scored briefs, of 3 in the run." in capsys.readouterr().out
