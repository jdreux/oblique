# What looks good

**Ryoji Ikeda leads, with Pauric Freeman beside him.** Julien set this direction on 2026-12-30: modern, high
resolution, precise, what a single shader can achieve, and no race with 3D. It replaces the dark, cinematic look of
Umbra as what a patch without another brief should aim for. Patches made before keep their look.

- [rubric.md](rubric.md): the look in short, six criteria from 1 to 5, and what makes a patch good or excellent.
- [references.md](references.md): the looks that the rubric is drawn from, and how to work in them.
- [`projects/precise`](../../projects/precise/README.md): four studies in this look, one shader each.

**Sign-off by Julien: pending.** Julien named the references but has not read the rubric or confirmed
the scores of its worked examples. Until then, treat both as a draft. After the sign-off, note the date here.

## Judging a patch

```bash
oblique critique projects.umbra.patch                        # the packet: about as slow as a contact sheet
oblique critique projects.umbra.patch --record verdict.json  # check a verdict and store it
```

The packet holds a contact sheet, two bursts, the hard checks below, a few metrics, the rubric and the
JSON Schema of a verdict. It is also written as `packet.json` beside the images. No model is called:
whoever asked for it looks at the images and is the judge. A verdict is:

```json
{
  "scores": {"composition": 4, "tonal_range": 3, "colour": 4, "motion": 4, "music": 4, "finish": 4},
  "overall": "One to three sentences.",
  "top_fixes": [{"criterion": "tonal_range", "observation": "What is seen, and where", "change": "What to do"}]
}
```

`--record` prints the mean and `excellent`, `good` or `not good`, and stores the verdict in
`.oblique/critiques/` with a hash of the patch: its file, plus the source and shaders of its own
modules. Helper files that it imports and Oblique's own modules are not in the hash. Give the same
`--set` and `--params` as for the packet; they are stored too.

## Hard checks

They need no model and do not change the scores. A failed one is a question, not a verdict: the
command still exits with 0. Values are measured on the frames as shown (display-encoded, 0 to 1), with
the luminance of `frame_analysis`; 0.02 is 5 of 255. In linear light the same number would be a much
lighter grey.

Hard-edged black and white fails `HIGHLIGHT_CLIP` by design, as white is one of its two colours. A pattern that
changes on every hit at an even brightness can fail `AUDIO_LINK`. `FLASH_RATE` counts for every look, and most
for this one: cut between patterns of equal brightness, and keep large white fields from blinking. It measures the
mean of the frame only, so passing it does not make a fast flicker safe for everyone.

| Code | Passes when | Notes |
| --- | --- | --- |
| `TRUE_BLACK` | At least 2% of the pixels are under 0.02 luminance, in half the frames or more | The value is the share of such frames. |
| `HIGHLIGHT_CLIP` | Under 5% of the pixels are clipped in every frame | Clipped is luminance over 0.99, as in `clipped_ratio`. The value is the worst frame. |
| `HUE_FAMILIES` | Saturated pixels fall into at most three hue clusters | A cluster is 60 degrees wide. The value is how many hold 95% of the saturated pixels of the whole span; 0 for a monochrome picture. |
| `FLASH_RATE` | At most 3 brightness swings within a second | As in `oblique check`. |
| `AUDIO_LINK` | `audio_reactivity.correlation` is at least 0.25 | Not applicable without audio, or when the audio never rises. |
| `SECTION_CONTRAST` | Frames of the groove and the breakdown of `test:groove` differ by a mean hash distance of 12 or more | 10 to 22 s against 25 to 30 s, one frame a second. With other audio, `test:groove` is rendered as well. Not applicable without audio. |
| `DEAD_AREA` | Under 30% of the area that is ever lit never changes | On a 64x36 grid, so grain does not count as change. |

Measured on 2026-12-29 at the default size, on llvmpipe:

| Patch | TRUE_BLACK | HIGHLIGHT_CLIP | HUE_FAMILIES | FLASH_RATE | AUDIO_LINK | SECTION_CONTRAST | DEAD_AREA |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `projects.umbra.patch` | **0.30** | 0.004 | 2 | 1 | 0.34 | 18.3 | 0 |
| `evals/gate2/shell/patch.py` | 0.67 | 0 | 2 | 0 | **0.20** | 20.6 | 0 |
| `evals/gate2/mcp/patch.py` | 0.98 | 0 | 2 | 1 | **0.13** | 21.9 | 0 |
| `projects.demo.demo_rotating_cube` | 1.00 | 0.048 | 2 | 0 | **0.21** | **8.9** | 0 |
| `tests/check_fixtures/ugly.py` | **0** | **0.30** | 1 | 0 | **0.02** | 31.0 | 0 |

Bold is a fail. Umbra fails `TRUE_BLACK`: its strata and lattice scenes hold almost no pixel under
0.02. Noise passes `SECTION_CONTRAST`, because every two frames of noise differ: the checks do not
replace looking.

## Other judges

- **Any agent** can judge a packet and store the verdict with `--record`.
- **Several verdicts**: `oblique.toolkit.critique.median_verdict([...])` returns the median score of
  each criterion, with the words of the nearest verdict. `rate(verdict)` gives the mean and the rating.
- **The Anthropic API**, for the eval suite: `oblique.toolkit.judge(packet)` sends the images and the
  rubric three times and returns the median. Needs `pip install -e '.[judge]'` and
  `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
  The model is the `model` argument, else `OBLIQUE_JUDGE_MODEL`, else `claude-opus-5-6` (which needs an
  account with 30-day data retention). Each call costs money, so it is never run in CI. It has only
  been tested against a fake client.
