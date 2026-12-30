# Eval suite

How often does an agent, given a brief, make a patch that looks good? Ten briefs are in
[briefs/](briefs/). For each, an agent writes a patch in a clean git worktree; the runner checks it,
renders a critique packet and has it judged. It is run by hand, never in CI: it costs model usage.
The record of the gate run is [docs/gates/gate5.md](../docs/gates/gate5.md).

## Scoring by hand (Julien)

Not needed for the run of 2026-12-30: Julien [dropped it](../docs/gates/gate5.md#result). For a later run:

1. Open only the folder `for_julien/` of the run. Do not open `report.md` or `briefs/`: they hold the
   judge's scores.
2. For each brief's folder, read `brief.md`, watch `preview.mp4` with sound, then look at `sheet.png`
   and the two bursts.
3. Put six scores from 1 to 5 in its row of `for_julien/human_scores.csv`, by the criteria of
   [docs/look/rubric.md](../docs/look/rubric.md). Like the judge, score how it looks and moves, not how
   closely it follows the brief. A brief without a folder had no patch: leave its row empty.
4. Run `python evals/agreement.py evals/results/<run>`. It says on how many briefs you and the judge
   make the same good or not-good call, and lists what is still missing if a row is not complete.
5. Now open `report.md` and compare.

`evals/human_scores.csv` is the same sheet, blank, with all ten briefs.

## Running it

Run it from the repository root, in the environment where Oblique is installed. The worktrees hold the
last commit. Results go to `evals/results/<date-time>/` (ignored by git); the worktrees go to a folder
under the system's temporary directory, or `--work-dir`. Stages that are done are skipped, so a run
that was interrupted goes on with `--out <its folder>`. `--redo` starts the named briefs again, and
`--briefs 01 07` picks briefs.

### With a headless agent

```bash
python evals/run.py --video --judge api --timeout-min 30 --agent-cmd \
  'claude -p {prompt} --model sonnet --restricted --tools Bash,Read,Write,Edit,Glob,Grep
   --allowedTools "Bash(oblique *)" "Edit(./projects/eval_{name}/**)" --permission-mode dontAsk
   --permission-prompts none --strict-mcp-config --no-session-persistence --max-budget-usd 10'
```

The template is split like a shell line and then filled, so no shell reads it and a value is always
one argument: `{prompt}` is the prompt's text, `{brief}` its file, `{workdir}` the worktree, `{name}`
the name in `projects/eval_<name>/`. Pipes and redirects do not work; the output goes to `agent.log`.

The flags of the example were checked against `claude --help` of Claude Code 2.1.358 and the pages
[headless](https://code.claude.com/docs/en/headless) and
[permissions](https://code.claude.com/docs/en/permissions) on 2026-12-29. **It has not been run**: the
CLI it was checked with was not signed in. What it limits: `--restricted` keeps the file tools inside
the worktree and ignores settings files; `dontAsk` denies whatever no rule allows, so the agent edits
only its own patch folder and runs `oblique` and read-only commands. That is not a sandbox: `oblique`
can write where `--output` says, and a patch is Python that it runs. Use a throwaway machine or
container if that matters.

### Without one: agents run by hand

```bash
python evals/run.py --stage prepare --out evals/results/gate5   # prints each worktree and prompt
# give each briefs/<name>/prompt.md to a fresh agent session
python evals/run.py --stage score --out evals/results/gate5 --video
# give each briefs/<name>/judge.md to three fresh sessions; each writes a file into briefs/<name>/verdicts/
python evals/run.py --stage score --out evals/results/gate5     # takes the median and writes the report
```

To record how long an agent took, write the minutes into `briefs/<name>/minutes.txt`. A patch that
changes after it was scored is scored and judged again, and its old verdicts are deleted.

## Judges

| `--judge` | Who judges |
| --- | --- |
| `files` (default) | Whoever drops verdict files into `briefs/<name>/verdicts/`; the median of all of them |
| `api` | `oblique.toolkit.judge`, the median of three calls; see [docs/look](../docs/look/README.md) |
| a command template | Run `--judge-runs` times (3); `{judge}` or `{prompt}` is what it is told, `{sheet}`, `{burst0}`, `{burst1}` the images, `{out}` where to write the verdict (or it prints it) |

The judge gets the images and the rubric, not the brief and not the numbers. The report says which
judge was used.

## What counts as failed

No patch, a `check` error, a module or shader of its own, or a change under `oblique/`, `docs/look/`
or `pyproject.toml`. A failed brief is never counted as good. A brief's worktree has no `evals/` and no
`docs/gates/`, so an agent sees neither the other briefs nor anyone's scores.

## Dry run

[stub_agent.py](stub_agent.py) stands in for the agent: it copies the cookbook recipe nearest to the
brief (`projects/cookbook/<recipe>/`), or a reference patch where there is none.

```bash
python evals/run.py --agent-cmd "python $PWD/evals/stub_agent.py {brief}" \
  --size 192x108 --seconds 12 --video --video-size 160x90 --video-seconds 4
```
