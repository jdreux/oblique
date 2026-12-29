# Gate 5: ten briefs

A mid-tier agent builds a patch for each of the ten briefs in [evals/briefs/](../../evals/briefs/).

Gate 5 is met when all of these hold:

- At least 8 of the 10 score “good” or better against [the rubric](../look/rubric.md) (mean at least
  3.5, no criterion under 3).
- All 10 pass `oblique check`.
- Julien, scoring without seeing the judge's scores, makes the same good or not-good call as the judge
  on at least 8 of the 10.

## Result

**Not run yet.**

## How the run is made

See [evals/README.md](../../evals/README.md). No signed-in headless agent or API key was available
when the suite was written, so the plan is the run by hand: `--stage prepare`, one fresh agent session
per prompt, `--stage score --video`, three fresh judge sessions per brief with the `files` judge, then
`--stage score` again. Julien then scores from `for_julien/` and runs `evals/agreement.py`.

## Record

- Date:
- Commit:
- Agent (model, how it was run, limits):
- Judge (model, how many verdicts per brief):
- Size and duration judged:
- Where the results are kept:

| Brief | Minutes | `check` | Failed hard checks | Composition | Tonal range | Colour | Motion | Music | Finish | Mean | Judge | Julien |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01-mono-grid | | | | | | | | | | | | |
| 02-warm-ambient | | | | | | | | | | | | |
| 03-hard-techno | | | | | | | | | | | | |
| 04-glitch | | | | | | | | | | | | |
| 05-organic | | | | | | | | | | | | |
| 06-geometric | | | | | | | | | | | | |
| 07-two-scenes | | | | | | | | | | | | |
| 08-line-field | | | | | | | | | | | | |
| 09-one-red | | | | | | | | | | | | |
| 10-dub-haze | | | | | | | | | | | | |

- Good or better: not run of 10
- Pass `check`: not run of 10
- Julien and the judge agree: not run of 10

## Notes

What the run showed about the guide, the tools and the modules.
