"""On how many briefs do Julien and the judge make the same good or not-good call?

    python evals/agreement.py evals/results/<run> [--human FILE]

Both calls follow the rubric: good is a mean of at least 3.5 with no criterion under 3. The scores are
read from <run>/for_julien/human_scores.csv unless --human says otherwise.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from oblique.toolkit.critique import CRITERIA, rate  # noqa: E402


class AgreementError(Exception):
    pass


def read_scores(path: Path, briefs: Sequence[str]) -> dict[str, dict[str, int]]:
    """His scores for every one of *briefs*. Anything missing or not 1 to 5 is refused, with every problem."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            missing = [c for c in ("brief", *CRITERIA) if c not in (reader.fieldnames or [])]
            if missing:
                raise AgreementError(f"{path} has no column {', '.join(missing)}.")
            rows = list(reader)
    except OSError as exc:
        raise AgreementError(f"Cannot read {path}: {exc.strerror}.") from exc
    scores: dict[str, dict[str, int]] = {}
    problems = []
    for row in rows:
        name = (row["brief"] or "").strip()
        if name not in briefs:
            continue
        values = {c: (row[c] or "").strip() for c in CRITERIA}
        bad = [c for c, value in values.items() if value not in ("1", "2", "3", "4", "5")]
        if bad:
            problems.append(f"{name}: {', '.join(bad)} need a whole number from 1 to 5")
        elif name in scores:
            problems.append(f"{name}: in the file twice")
        else:
            scores[name] = {c: int(value) for c, value in values.items()}
    listed = {(row["brief"] or "").strip() for row in rows}
    problems += [f"{name}: no row" for name in briefs if name not in listed]
    if problems:
        raise AgreementError(f"{path} is not complete:\n  " + "\n  ".join(problems))
    return scores


def is_good(scores: dict[str, int]) -> bool:
    return rate({"scores": scores})[1] != "not good"


def compare(run: Path, human: Path | None = None) -> dict:
    """Briefs without a patch are not good by definition; there is nothing to score, so they are counted apart."""
    briefs = json.loads((run / "run.json").read_text())["briefs"]
    no_patch = []
    judged: dict[str, dict[str, int]] = {}
    waiting = []
    for name in briefs:
        folder = run / "briefs" / name
        state = json.loads((folder / "state.json").read_text()) if (folder / "state.json").exists() else {}
        if state.get("has_patch") is False:
            no_patch.append(name)
        elif (folder / "verdict.json").exists():
            judged[name] = json.loads((folder / "verdict.json").read_text())["scores"]
        else:
            waiting.append(name)
    if waiting:
        raise AgreementError(f"The judge has no verdict yet for: {', '.join(waiting)}.")
    mine = read_scores(human or run / "for_julien" / "human_scores.csv", list(judged))
    calls = {name: (is_good(mine[name]), is_good(judged[name])) for name in judged}
    return {
        "calls": calls,
        "agree": sum(a == b for a, b in calls.values()),
        "no_patch": no_patch,
        "briefs": len(briefs),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="The results folder of the run.")
    parser.add_argument("--human", type=Path, help="His CSV, if it is not in the run's for_julien folder.")
    args = parser.parse_args(argv)
    try:
        result = compare(args.run, args.human)
    except (AgreementError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    words = {True: "good", False: "not good"}
    for name, (human, judge) in result["calls"].items():
        print(f"{'same  ' if human == judge else 'differ'}  {name}: Julien {words[human]}, judge {words[judge]}")
    print(f"Same call on {result['agree']} of {len(result['calls'])} scored briefs, of {result['briefs']} in the run.")
    if result["no_patch"]:
        print(f"No patch, not good and not counted above: {', '.join(result['no_patch'])}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
