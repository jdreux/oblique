"""The eval suite: how often an agent, given a brief, makes a patch that looks good.

Each brief in evals/briefs/ gets a clean git worktree, in which an agent writes a patch. The patch is
then checked, rendered into a critique packet and judged. Everything is kept under --out, stages that
are already done are skipped, and the report is made from what is on disk.

    python evals/run.py --agent-cmd 'CMD ... {prompt}' --judge api
    python evals/run.py --stage prepare                       # worktrees and prompts, for agents run by hand
    python evals/run.py --stage score --out evals/results/X   # check, render and judge what they wrote
    python evals/run.py --stage report --out evals/results/X

See evals/README.md. It is run by hand: it costs model usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from oblique.core.errors import ObliqueError  # noqa: E402
from oblique.toolkit.critique import CRITERIA, CritiquePacket, check_verdict, median_verdict, rate  # noqa: E402

BRIEFS = REPO / "evals" / "briefs"
RESULTS = REPO / "evals" / "results"
CHECK_SECONDS = 24.0
# What a worktree must not hold: the other briefs, the earlier trials and the gate records.
HIDDEN = ("evals", "docs/gates")
LIBRARY = ("oblique/", "docs/look/", "pyproject.toml")  # a change here changes what is measured
AUDIO_NOTES = {
    "none": "There is no sound: open no audio and give the picture phrasing of its own.",
}
JUDGE_NOTE = (
    "The picture is judged on test:groove, a 47 s track at 126 BPM with a breakdown, unless the brief names another."
)


@dataclass
class Brief:
    name: str  # 01-mono-grid
    audio: str  # an audio source for the tools, or "none"
    text: str

    @property
    def slug(self) -> str:
        """The name as part of a Python module name."""
        return re.sub(r"\W", "_", self.name.split("-", 1)[-1])

    @property
    def patch_dir(self) -> str:
        return f"projects/eval_{self.slug}"

    @property
    def tool_audio(self) -> str:
        return "test:silence" if self.audio == "none" else self.audio


def load_briefs(wanted: Sequence[str] | None = None, folder: Path = BRIEFS) -> list[Brief]:
    """The briefs, all or those whose name starts with one of *wanted*."""
    briefs = []
    for path in sorted(folder.glob("[0-9]*.md")):
        text = path.read_text(encoding="utf-8")
        audio = re.search(r"^Audio:\s*(\S+)", text, re.MULTILINE)
        if audio is None:
            raise SystemExit(f"{path} has no 'Audio:' line.")
        briefs.append(Brief(path.stem, audio.group(1), text))
    if wanted:
        missing = [w for w in wanted if not any(b.name.startswith(w) for b in briefs)]
        if missing:
            raise SystemExit(f"No brief starts with: {', '.join(missing)}")
        briefs = [b for b in briefs if any(b.name.startswith(w) for w in wanted)]
    if not briefs:
        raise SystemExit(f"No briefs in {folder}.")
    return briefs


def fill(template: str, values: dict[str, str]) -> list[str]:
    """The arguments of a command template, with {placeholders} filled in.

    The template is split like a shell line first and filled after, so a value is always part of one
    argument and no shell ever reads it. Braces that are not a known placeholder stay as they are.
    """
    pattern = re.compile("|".join(re.escape("{" + key + "}") for key in values))
    return [pattern.sub(lambda match: values[match.group(0)[1:-1]], token) for token in shlex.split(template)]


def build_prompt(brief: Brief, workdir: Path, frame: str, by_hand: bool = False) -> str:
    """The frame and the brief. *by_hand*: the runner does not start the agent, so it sets up its own shell."""
    if by_hand:
        env_note = f"Begin every command with `PYTHONPATH={workdir} PATH={Path(sys.executable).parent}:$PATH`."
    else:
        env_note = "`oblique` is on your PATH and uses this checkout: run it plainly, as `oblique ...`."
    values = {
        "{env_note}": env_note,
        "{workdir}": str(workdir),
        "{name}": brief.slug,
        "{audio}": brief.audio,
        "{audio_note}": AUDIO_NOTES.get(brief.audio, JUDGE_NOTE),
    }
    frame = re.sub("|".join(map(re.escape, values)), lambda match: values[match.group(0)], frame)
    return f"{frame.strip()}\n\n{brief.text.strip()}\n"


def run_command(args: list[str], cwd: Path, env: dict[str, str], log: Path | None, timeout: float) -> tuple[int, str]:
    """Run *args*, kill its whole process group after *timeout* seconds, and return the exit code and stdout."""
    with tempfile.TemporaryFile("w+") as out, open(log or os.devnull, "w") as errors:
        process = subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=errors,
            text=True,
            start_new_session=True,
        )
        try:
            code = process.wait(timeout)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        out.seek(0)
        output = out.read()
    if log is not None:
        with open(log, "a") as record:
            record.write(output)
    return code, output


def tool_env(workdir: Path) -> dict[str, str]:
    """The environment in which ``oblique`` and ``python`` mean the code of *workdir*."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(workdir)
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
    return env


class Toolchain:
    """The Oblique commands that score a patch, each in a process of its own."""

    def __init__(self, size: tuple[int, int], seconds: float | None, video_size: tuple[int, int], video_seconds: float):
        self.size, self.seconds = size, seconds
        self.video_size, self.video_seconds = video_size, video_seconds

    def _run(self, workdir: Path, arguments: list[str], log: Path) -> dict[str, Any]:
        command = [sys.executable, "-m", "oblique.cli", *arguments, "--json"]
        _, output = run_command(command, workdir, tool_env(workdir), log, 3600)
        try:
            data = json.loads(output)
        except ValueError:
            raise ObliqueError("INTERNAL", f"'oblique {arguments[0]}' gave no result; see {log}.") from None
        if not data["ok"]:
            raise ObliqueError(data["error"]["code"], data["error"]["message"])
        return data["result"]

    def _common(self, patch: str, audio: str, size: tuple[int, int]) -> list[str]:
        return [patch, "--audio", audio, "--width", str(size[0]), "--height", str(size[1])]

    def check(self, workdir: Path, patch: str, audio: str, log: Path) -> dict[str, Any]:
        seconds = min(CHECK_SECONDS, self.seconds or CHECK_SECONDS)
        arguments = ["check", *self._common(patch, audio, self.size), "--duration", str(seconds)]
        return self._run(workdir, arguments, log)

    def critique(self, workdir: Path, patch: str, audio: str, out: Path, log: Path) -> dict[str, Any]:
        arguments = ["critique", *self._common(patch, audio, self.size), "--out-dir", str(out)]
        if self.seconds:
            arguments += ["--duration", str(self.seconds)]
        return self._run(workdir, arguments, log)

    def video(self, workdir: Path, patch: str, audio: str, out: Path, log: Path) -> None:
        arguments = ["render", *self._common(patch, audio, self.video_size), "--fps", "30"]
        arguments += ["--duration", str(self.video_seconds), "--output", str(out)]
        self._run(workdir, arguments, log)


class Judge:
    """``files``: verdicts that someone drops. ``api``: toolkit.judge. Anything else is a command template."""

    def __init__(self, spec: str, runs: int = 3, timeout: float = 1800):
        self.spec, self.runs, self.timeout = spec, runs, timeout

    @property
    def label(self) -> str:
        if self.spec == "files":
            return "files (verdict files written by agent sessions; median per brief)"
        if self.spec == "api":
            return "api (oblique.toolkit.judge, median of 3 calls)"
        return f"command (median of {self.runs} runs): {self.spec}"

    def run(self, folder: Path, workdir: Path) -> None:
        """Add verdict files to *folder*/verdicts, for judges that the runner itself calls."""
        if self.spec == "files":
            return
        verdicts = folder / "verdicts"
        if self.spec == "api":
            from oblique.toolkit.judge import judge

            packet = CritiquePacket(**json.loads((folder / "critique" / "packet.json").read_text()))
            _write_json(verdicts / "api.json", judge(packet))
            return
        packet = json.loads((folder / "critique" / "packet.json").read_text())
        for number in range(1, self.runs + 1):
            out = verdicts / f"cmd-{number}.json"
            if out.exists():
                continue
            judging = folder / "judge.md"
            values = {
                "judge": str(judging),
                "prompt": judging.read_text(),
                "sheet": packet["sheet_path"],
                "burst0": packet["burst_paths"][0],
                "burst1": packet["burst_paths"][1],
                "out": str(out),
                "workdir": str(workdir),
            }
            log = folder / f"judge-{number}.log"
            _, output = run_command(fill(self.spec, values), folder, tool_env(workdir), log, self.timeout)
            if not out.exists():  # the judge printed the verdict instead of writing it
                found = re.search(r"\{.*\}", output, re.DOTALL)
                if found is None:
                    raise ObliqueError("VERDICT_INVALID", f"The judge wrote and printed no verdict; see {log}.")
                _write_json(out, check_verdict(json.loads(found.group(0))))


def judge_prompt(folder: Path, packet: dict[str, Any]) -> str:
    """What a judge is told: the images, the rubric and where the verdict goes. No brief and no numbers."""
    images = [packet["sheet_path"], *packet["burst_paths"]]
    listing = "\n".join(f"- {path}" for path in images)
    schema = json.dumps(packet["verdict_schema"], indent=2)
    return (
        "Judge how this patch looks. Open and look at every image, then score it by the rubric alone.\n"
        "Read no other file: not the patch, not other verdicts.\n\n"
        f"{listing}\n\n{packet['rubric']}\n"
        f"Write your verdict as JSON to {folder / 'verdicts'}/<a name of your own>.json (or print only the JSON). "
        f"It follows this schema:\n\n{schema}\n"
    )


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if done.returncode:
        raise ObliqueError("IO_ERROR", f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


class Suite:
    """One run of the eval suite: the folder *out*, the worktrees beside it and the settings in run.json."""

    def __init__(self, out: Path, repo: Path = REPO, work_dir: Path | None = None):
        self.out, self.repo = out.resolve(), repo.resolve()
        path = self.out / "run.json"
        if path.exists():
            self.settings = json.loads(path.read_text())
        else:
            work = work_dir or Path(tempfile.gettempdir()) / "oblique-evals" / self.out.name
            commit = git("rev-parse", "HEAD", cwd=self.repo).strip()
            self.settings = {"commit": commit, "work_dir": str(work.resolve()), "briefs": []}
            if git("status", "--porcelain", cwd=self.repo).strip():
                print("Note: the worktrees hold the last commit, without the uncommitted changes.", file=sys.stderr)

    def folder(self, brief: Brief) -> Path:
        return self.out / "briefs" / brief.name

    def workdir(self, brief: Brief) -> Path:
        return Path(self.settings["work_dir"]) / brief.name

    def state(self, name: str) -> dict[str, Any]:
        path = self.out / "briefs" / name / "state.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def _save(self, brief: Brief, state: dict[str, Any]) -> None:
        _write_json(self.folder(brief) / "state.json", state)

    # -- stages ----------------------------------------------------------

    def prepare(self, brief: Brief, by_hand: bool = False) -> Path:
        """Make the worktree and the prompt. An existing one is left as it is."""
        folder, workdir = self.folder(brief), self.workdir(brief)
        folder.mkdir(parents=True, exist_ok=True)
        if brief.name not in self.settings["briefs"]:
            self.settings["briefs"] = sorted([*self.settings["briefs"], brief.name])
        _write_json(self.out / "run.json", self.settings)
        if not (workdir / ".git").exists():
            git("worktree", "prune", cwd=self.repo)
            workdir.parent.mkdir(parents=True, exist_ok=True)
            git("worktree", "add", "--detach", str(workdir), self.settings["commit"], cwd=self.repo)
            for hidden in HIDDEN:
                shutil.rmtree(workdir / hidden, ignore_errors=True)
            kept = folder / "patch"
            if kept.is_dir():  # the worktree was lost after the agent ran
                shutil.copytree(kept, workdir / brief.patch_dir)
        frame = (BRIEFS / "_frame.md").read_text(encoding="utf-8")
        (folder / "prompt.md").write_text(build_prompt(brief, workdir, frame, by_hand), encoding="utf-8")
        (folder / "brief.md").write_text(brief.text, encoding="utf-8")
        return workdir

    def agent(self, brief: Brief, template: str, timeout_min: float) -> None:
        state = self.state(brief.name)
        if "agent" in state:
            return
        folder, workdir = self.folder(brief), self.workdir(brief)
        prompt = folder / "prompt.md"
        values = {
            "brief": str(prompt),
            "prompt": prompt.read_text(encoding="utf-8"),
            "workdir": str(workdir),
            "name": brief.slug,
        }
        started = time.monotonic()
        try:
            code, _ = run_command(
                fill(template, values), workdir, tool_env(workdir), folder / "agent.log", timeout_min * 60
            )
            result = {"status": "ok" if code == 0 else "error", "exit_code": code}
        except subprocess.TimeoutExpired:
            result = {"status": "timeout"}
        except OSError as exc:  # the command itself cannot run: not the agent's doing, so try again next time
            raise ObliqueError("IO_ERROR", f"Cannot run the agent command: {exc}") from exc
        result["minutes"] = round((time.monotonic() - started) / 60, 2)
        self._save(brief, {**state, "agent": result})

    def score(self, brief: Brief, tools: Toolchain, judge: Judge, video: bool = False) -> None:
        """Check, render and judge what is in the brief's worktree. Only what is missing is made."""
        folder, workdir = self.folder(brief), self.workdir(brief)
        state = self._look_at_patch(brief)
        if not state["has_patch"]:
            self._save(brief, state)
            return
        patch = f"{brief.patch_dir}/patch.py"
        log, packet = folder / "score.log", folder / "critique" / "packet.json"
        errors: dict[str, str] = {}

        def attempt(step: str, output: Path | None, action: Callable[[], None]) -> None:
            if output is not None and output.exists():
                return
            try:
                action()
            except Exception as exc:  # one failing step must not stop the others
                errors[step] = f"{type(exc).__name__}: {exc}"

        def check() -> None:
            _write_json(folder / "check.json", tools.check(workdir, patch, brief.tool_audio, log))

        def preview() -> None:
            tools.video(workdir, patch, brief.tool_audio, folder / "preview.mp4", log)

        attempt("check", folder / "check.json", check)
        attempt("critique", packet, lambda: self._critique(tools, brief, patch, log))
        if video:
            attempt("video", folder / "preview.mp4", preview)
        if packet.exists():
            state["judge"] = judge.label
            # Verdict files may arrive or change at any time, so they are read on every run.
            done = None if judge.spec == "files" else folder / "verdict.json"
            attempt("judge", done, lambda: self._judge(judge, brief, state))
        if errors:
            state["errors"] = errors
        self._save(brief, state)

    def _look_at_patch(self, brief: Brief) -> dict[str, Any]:
        """The brief's state with the patch as it is now: kept in the results, and held to the rules."""
        folder, source = self.folder(brief), self.workdir(brief) / brief.patch_dir
        state = self.state(brief.name)
        digest = _hash_folder(source)
        if digest != state.get("patch_hash"):  # a new or changed patch: what was made of the old one goes
            for name in ("check.json", "verdict.json", "preview.mp4", "judge.md"):
                (folder / name).unlink(missing_ok=True)
            for name in ("critique", "verdicts", "patch"):
                shutil.rmtree(folder / name, ignore_errors=True)
            state["patch_hash"] = digest
        state["audio"] = brief.audio
        state["has_patch"] = (source / "patch.py").is_file()
        state.pop("errors", None)
        if state["has_patch"]:
            shutil.copytree(source, folder / "patch", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            state["violations"], state["other_changes"] = self.inspect_worktree(brief)
            (folder / "verdicts").mkdir(exist_ok=True)
        return state

    def _critique(self, tools: Toolchain, brief: Brief, patch: str, log: Path) -> None:
        folder = self.folder(brief)
        packet = tools.critique(self.workdir(brief), patch, brief.tool_audio, folder / "critique", log)
        _write_json(folder / "critique" / "packet.json", packet)
        (folder / "judge.md").write_text(judge_prompt(folder, packet), encoding="utf-8")

    def _judge(self, judge: Judge, brief: Brief, state: dict[str, Any]) -> None:
        folder = self.folder(brief)
        judge.run(folder, self.workdir(brief))
        verdicts, invalid = [], []
        for path in sorted((folder / "verdicts").glob("*.json")):
            try:
                verdicts.append(check_verdict(json.loads(path.read_text(encoding="utf-8"))))
            except (ValueError, ObliqueError) as exc:
                invalid.append(f"{path.name}: {exc}")
        state["verdicts"] = len(verdicts)
        (folder / "verdict.json").unlink(missing_ok=True)
        if verdicts:
            _write_json(folder / "verdict.json", median_verdict(verdicts))
        if invalid:
            raise ObliqueError("VERDICT_INVALID", "; ".join(invalid))

    def inspect_worktree(self, brief: Brief) -> tuple[list[str], list[str]]:
        """What breaks the rules (own modules or shaders, changes to the library), and other changes outside."""
        workdir = self.workdir(brief)
        source = workdir / brief.patch_dir
        violations = [f"own shader: {p.name}" for p in sorted(source.rglob("*")) if p.suffix in (".frag", ".glsl")]
        for path in sorted(source.rglob("*.py")):
            if re.search(r"@oblique_module|\(\s*BaseAVModule\b", path.read_text(errors="replace")):
                violations.append(f"own module: {path.name}")
        changed = git("diff", "--name-only", self.settings["commit"], cwd=workdir).splitlines()
        changed += git("ls-files", "--others", "--exclude-standard", cwd=workdir).splitlines()
        other = []
        for name in sorted(set(changed)):
            if name.startswith((f"{brief.patch_dir}/", *(f"{hidden}/" for hidden in HIDDEN))):
                continue
            if "__pycache__" in name:
                continue
            (violations if name.startswith(LIBRARY) else other).append(
                f"changed {name}" if name.startswith(LIBRARY) else name
            )
        return violations, other

    # -- report ----------------------------------------------------------

    def row(self, name: str) -> dict[str, Any]:
        """What is on disk about one brief."""
        folder, state = self.out / "briefs" / name, self.state(name)
        row: dict[str, Any] = {"name": name, "state": state, "check": None, "packet": None, "verdict": None}
        for key, path in (("check", "check.json"), ("packet", "critique/packet.json"), ("verdict", "verdict.json")):
            if (folder / path).exists():
                row[key] = json.loads((folder / path).read_text())
        failed = []
        if "has_patch" in state and not state["has_patch"]:
            failed.append("no patch")
        failed += state.get("violations", [])
        if row["check"] and row["check"]["status"] == "fail":
            failed.append("check failed")
        row["failed"] = failed
        minutes = folder / "minutes.txt"  # for an agent that was run by hand
        agent = state.get("agent", {})
        row["minutes"] = agent.get("minutes", minutes.read_text().strip() if minutes.exists() else "-")
        row["rating"] = rate(row["verdict"])[1] if row["verdict"] else None
        return row

    def report(self) -> Path:
        """Write report.md and the folder for_julien/ from what is on disk."""
        rows = [self.row(name) for name in self.settings["briefs"]]
        total = len(rows)
        good = sum(1 for r in rows if r["rating"] not in (None, "not good") and not r["failed"])
        passed = sum(1 for r in rows if r["check"] and r["check"]["status"] != "fail")
        judged = sum(1 for r in rows if r["verdict"])
        judges = sorted({r["state"]["judge"] for r in rows if "judge" in r["state"]})
        lines = [
            "# Eval report",
            "",
            f"Commit `{self.settings['commit'][:10]}`. Judge: {'; '.join(judges) or 'none yet'}.",
            "",
            f"- Good or better, with a sound patch: **{good} of {total}**",
            f"- Pass `oblique check`: **{passed} of {total}**",
            f"- Judged: {judged} of {total}",
            "",
            "| Brief | Agent | Min | Check | Failed hard checks | "
            + " | ".join(CRITERIA)
            + " | Mean | Result | Sheet |",
            "|---" * (len(CRITERIA) + 8) + "|",
        ]
        notes = []
        for row in rows:
            name, state = row["name"], row["state"]
            agent = state.get("agent", {})
            check = row["check"]
            codes = sorted({f["code"] for f in check["findings"]}) if check else []
            check_text = "-" if not check else " ".join([check["status"], *codes])
            hard = [c["code"] for c in row["packet"]["hard_checks"] if c["status"] == "fail"] if row["packet"] else []
            verdict = row["verdict"]
            scores = [str(verdict["scores"][c]) if verdict else "-" for c in CRITERIA]
            mean = f"{rate(verdict)[0]:.2f}" if verdict else "-"
            if row["failed"]:
                result = "failed: " + ", ".join(row["failed"])
            elif row["rating"]:
                result = row["rating"]
            else:
                result = "awaiting verdict" if row["packet"] else "not scored"
            sheet = f"[sheet](briefs/{name}/critique/sheet.png)" if row["packet"] else "-"
            cells = [name, agent.get("status", "by hand"), str(row["minutes"]), check_text, " ".join(hard) or "-"]
            lines.append("| " + " | ".join([*cells, *scores, mean, result, sheet]) + " |")
            if verdict:
                notes.append(f"- **{name}** ({state.get('verdicts', '?')} verdicts): {verdict['overall']}")
            for step, message in state.get("errors", {}).items():
                notes.append(f"- **{name}** {step} error: {message}")
            if state.get("other_changes"):
                notes.append(f"- **{name}** also changed: {', '.join(state['other_changes'])}")
        if notes:
            lines += ["", "## Notes", "", *notes]
        path = self.out / "report.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.for_julien()
        return path

    def for_julien(self) -> None:
        """Sheets, bursts, videos, briefs and a blank CSV: nothing that tells what the judge thought."""
        target = self.out / "for_julien"
        target.mkdir(exist_ok=True)
        for name in self.settings["briefs"]:
            source = self.out / "briefs" / name
            files = [source / "brief.md", source / "preview.mp4"]
            files += [source / "critique" / n for n in ("sheet.png", "burst_0.png", "burst_1.png")]
            shutil.rmtree(target / name, ignore_errors=True)
            if (source / "critique" / "sheet.png").exists():
                (target / name).mkdir()
                for file in files:
                    if file.exists():
                        shutil.copy(file, target / name / file.name)
        readme = self.repo / "evals" / "README.md"
        if readme.exists():
            shutil.copy(readme, target / "README.md")
        _add_rows(target / "human_scores.csv", self.settings["briefs"])


def _add_rows(path: Path, briefs: Sequence[str]) -> None:
    """A blank CSV, or the rows of briefs that it does not have yet. What he has filled in stays."""
    header = ",".join(["brief", *CRITERIA])
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else [header]
    listed = {line.split(",")[0] for line in lines}
    missing = [name + "," * len(CRITERIA) for name in briefs if name not in listed]
    if missing:
        path.write_text("\n".join([*lines, *missing]) + "\n", encoding="utf-8")


def _hash_folder(folder: Path) -> str | None:
    if not folder.is_dir():
        return None
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        digest.update(f"{path.relative_to(folder)}\0".encode() + path.read_bytes() + b"\0")
    return digest.hexdigest()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _size(text: str) -> tuple[int, int]:
    width, _, height = text.partition("x")
    return int(width), int(height)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent-cmd", help="Command of the agent. {brief} {prompt} {workdir} {name} are filled in.")
    parser.add_argument("--briefs", nargs="+", metavar="NAME", help="Only the briefs whose names start like this.")
    parser.add_argument("--out", type=Path, help="Results folder. A new one, or the newest for score and report.")
    parser.add_argument("--work-dir", type=Path, help="Where the worktrees go (first run of a results folder).")
    parser.add_argument("--timeout-min", type=float, default=30, help="Minutes an agent gets for one brief.")
    parser.add_argument("--stage", choices=("all", "prepare", "score", "report"), default="all")
    parser.add_argument("--judge", default="files", help="files, api, or a command template.")
    parser.add_argument("--judge-runs", type=int, default=3, help="Times a command judge is asked per brief.")
    parser.add_argument("--video", action="store_true", help="Also make a preview with sound (slow).")
    parser.add_argument("--size", type=_size, default=(480, 270), help="Size for check and critique, such as 480x270.")
    parser.add_argument("--seconds", type=float, help="Judge only this much (for dry runs).")
    parser.add_argument("--video-size", type=_size, default=(640, 360))
    parser.add_argument("--video-seconds", type=float, default=47.0)
    parser.add_argument("--redo", action="store_true", help="Delete what is kept for the briefs, worktrees included.")
    args = parser.parse_args(argv)
    if args.stage == "all" and not args.agent_cmd:
        parser.error("--agent-cmd is needed, unless --stage is prepare, score or report")
    return args


def _newest_run() -> Path:
    runs = sorted(RESULTS.glob("*/run.json"), key=lambda p: p.stat().st_mtime)
    if not runs:
        raise SystemExit(f"No run in {RESULTS}; give --out.")
    return runs[-1].parent


def run_brief(suite: Suite, brief: Brief, args: argparse.Namespace, tools: Toolchain, judge: Judge) -> None:
    """The stages that *args* asks for, on one brief."""
    if args.redo and args.stage != "score":
        if suite.workdir(brief).exists():
            git("worktree", "remove", "--force", str(suite.workdir(brief)), cwd=suite.repo)
        shutil.rmtree(suite.folder(brief), ignore_errors=True)
    if args.stage in ("all", "prepare"):
        workdir = suite.prepare(brief, by_hand=args.stage == "prepare")
        if args.stage == "prepare":
            print(f"{brief.name}\n  workdir: {workdir}\n  prompt:  {suite.folder(brief) / 'prompt.md'}")
    if args.stage == "all":
        print(f"{brief.name}: agent", flush=True)
        suite.agent(brief, args.agent_cmd, args.timeout_min)
    if args.stage in ("all", "score"):
        print(f"{brief.name}: score", flush=True)
        suite.score(brief, tools, judge, args.video)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out = args.out
    if out is None:
        out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}" if args.stage in ("all", "prepare") else _newest_run()
    if args.stage in ("score", "report") and not (out / "run.json").exists():
        raise SystemExit(f"{out} holds no run.")
    suite = Suite(out, work_dir=args.work_dir)
    briefs = load_briefs(args.briefs)
    if args.stage in ("score", "report") and not args.briefs:
        briefs = [b for b in briefs if b.name in suite.settings["briefs"]]
    tools = Toolchain(args.size, args.seconds, args.video_size, args.video_seconds)
    judge = Judge(args.judge, args.judge_runs)
    print(f"Results: {suite.out}")
    for brief in [] if args.stage == "report" else briefs:
        try:
            run_brief(suite, brief, args, tools, judge)
        except Exception as exc:  # one failing brief never stops the rest
            print(f"{brief.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            suite._save(brief, {**suite.state(brief.name), "errors": {"run": str(exc)}})
        suite.report()
    if args.stage != "prepare":
        print(f"Report: {suite.report()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
