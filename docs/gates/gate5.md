# Gate 5: ten briefs

A mid-tier agent builds a patch for each of ten briefs. The eval suite, its briefs and the rubric
are removed since; they are in [the repository's history](https://github.com/jdreux/oblique/tree/77043a3/evals).

Gate 5 was to be met when all of these hold:

- At least 8 of the 10 score “good” or better against the rubric (mean at least
  3.5, no criterion under 3).
- All 10 pass `oblique check`.
- Julien, scoring without seeing the judge's scores, makes the same good or not-good call as the judge
  on at least 8 of the 10.

## Result

**Dropped on 2026-12-30, by Julien's decision. The gate has not passed.** The part that needs no person was
met, and Julien did not score. A patch that an agent builds from start to finish is not how Julien wants to work: the
artist starts with an idea, looks at it in the editor, swaps a module, and builds on it together with the agent.
Nothing waits for this gate any more.

| Condition | Measured |
| --- | --- |
| At least 8 of 10 “good” or better | 10 of 10 (4 of them “excellent”) |
| All 10 pass `oblique check` | 10 of 10; 4 with warnings |
| Julien makes the same call as the judge on at least 8 of 10 | **Dropped**, not measured |

Six briefs were renamed or reworded later that day (02, 03, 04, 08, 09 and 10), so these scores belong to the earlier
wording. The table uses the later names; the kept results use the old ones. The briefs have since been removed.

How far to trust the 10 of 10:

- Two scores have no margin. 01-mono-grid and 02-warm-slow have a mean of exactly 3.50, and one of
  the three judges of 02 gave 3.33, which is not good. Without them it would be 8.
- One patch was built per brief. A second run would give other patches and other scores.
- Agents and judges are models of one family, and nobody has compared the judge with a person.
  Three verdicts per brief mostly agreed to the point, which shows a steady judge, not a right one.
- Only the first brief was built within the suite's 30 minutes. The agents ran five at a time on a
  machine with four cores and no graphics card, where a contact sheet takes minutes; no limit was
  enforced.

## How the run was made

By hand, as in `evals/README.md`, as no signed-in headless agent or API key was
available: `--stage prepare`, one fresh agent per prompt, `--stage score`, three fresh judges per brief
who saw only the images and the rubric, then `--stage score` again. Every patch was scored as first
delivered: no agent was asked for a second try, and no prompt, rubric or threshold was changed.

## Record

- Date: 2026-12-30
- Commit: `e3c476a`
- Agent (model, how it was run, limits): Claude Sonnet, one fresh subagent per brief, told only to follow
  its `prompt.md`; no time limit enforced
- Judge (model, how many verdicts per brief): Claude Opus, three fresh subagents per brief; the median
  per criterion
- Size and duration judged: 480x270, 24 cells over the whole piece (47 s on `test:groove`, 10 s on
  `test:click120` for 01, 48 s without sound for 02 and 09) and two bursts of 8 frames
- Where the results are kept: the project's files, `phase5/gate5/` (not in git)

| Brief | Minutes | `check` | Failed hard checks | Composition | Tonal range | Colour | Motion | Music | Finish | Mean | Judge | Julien |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01-mono-grid | 14.9 | warn NOT_AUDIO_REACTIVE STATIC | SECTION_CONTRAST DEAD_AREA | 4 | 3 | 5 | 3 | 3 | 3 | 3.50 | good | - |
| 02-warm-slow | 32.6 | pass | - | 3 | 3 | 4 | 4 | 4 | 3 | 3.50 | good | - |
| 03-hard-fast | 33.6 | pass | - | 4 | 4 | 5 | 4 | 5 | 4 | 4.33 | excellent | - |
| 04-broken-signal | 30.5 | pass | AUDIO_LINK | 5 | 4 | 5 | 4 | 4 | 4 | 4.33 | excellent | - |
| 05-organic | 83.0 | warn TEXTURE_MEMORY | - | 4 | 4 | 5 | 5 | 5 | 4 | 4.50 | excellent | - |
| 06-geometric | 39.7 | warn TEXTURE_MEMORY | AUDIO_LINK SECTION_CONTRAST | 4 | 5 | 5 | 4 | 5 | 4 | 4.50 | excellent | - |
| 07-two-scenes | 80.6 | pass | - | 4 | 4 | 5 | 4 | 5 | 3 | 4.17 | good | - |
| 08-line-field | 46.3 | pass | AUDIO_LINK | 4 | 4 | 5 | 4 | 5 | 3 | 4.17 | good | - |
| 09-one-accent | 39.4 | warn STATIC | - | 4 | 3 | 5 | 4 | 3 | 3 | 3.67 | good | - |
| 10-long-echoes | 38.7 | pass | AUDIO_LINK SECTION_CONTRAST | 4 | 4 | 5 | 3 | 4 | 4 | 4.00 | good | - |

- Good or better: 10 of 10
- Pass `check`: 10 of 10
- Julien and the judge agree: not measured, dropped

## Notes

What the run showed about the guide, the tools and the modules:

- **Colour is solved, finish is not.** Colour got 5 on nine briefs. Finish never got more than 4, and 3
  on five: thin lines that look stepped or beat into moiré where many are packed together (07, 08), and
  shapes too dim or too bare (01, 09) or evenly blurred (02).
- **Motion lacks travel.** The judges' most repeated remark is one framing and one size for the whole
  piece, and drops that stay alike from start to end (03, 04, 06, 10).
- **`AUDIO_LINK` failed on four good patches** (04, 06, 08, 10) which the judges gave 4 or 5 for music.
  It compares onsets in the sound with how much the whole frame changes, and these react in a small
  part of the picture. Read it as a hint. `SECTION_CONTRAST` failed on 06, also with 5 for music.
- **The vocabulary carries.** `ShapesModule`, `TransformModule` and `PaletteModule` are in nearly every
  patch, and nobody needed a module or shader of their own. Four agents made small source
  images in Python and brought them in with `MediaModule` (04, 05, 08, 09); the head in 04 is one.
- **Many small passes cost.** 05 (about 990 MB of textures at 1080p) and 06 (132 passes, about 1960 MB)
  are over the 512 MB limit of `check`, because each line or cell is its own shape. They look among the
  best and may not hold 60 fps. A module that draws many lines or shapes from a list in one pass would
  fix this.
- **An agent misses its own weakest work.** Five agents scored themselves with `critique --record`.
  Four came within 0.35 of the judges; 01 gave itself 4.00 and got 3.50.
