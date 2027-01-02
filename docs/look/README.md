# Looking at a patch

Oblique has no look of its own, and whether a patch looks good is the artist's to say. This page is about what to
look at, and about the faults that can be measured. [references.md](references.md) is about working from a direction,
with techniques for different kinds of picture.

```bash
oblique critique projects.umbra.patch   # about as slow as a contact sheet
```

It gives a contact sheet, two bursts of consecutive frames, the fault checks below and a few metrics, also as
`packet.json` beside the images. It gives no score.

## What to look at

- **Direction:** does it do what the artist asked for, clearly and precisely? No look is better than another: bright or
  dark, hard or soft, flat or deep, sparse or dense.
- **Form:** what is the one thing to look at, and does it still read when the picture is small? Detail everywhere is
  the same as detail nowhere.
- **Placing:** a form that sits in the middle at one size throughout is the default, not a choice.
- **Tone:** is black really black, and is the brightest light where the eye should go? Bloom and feedback lift the blacks.
- **Colour:** does each change of colour mark something?
- **Motion:** in a burst, can you follow a form from frame to frame? Across the sheet, does the picture travel, or
  could its end be swapped with its start? A picture may also hold still and then cut, by a rule you can see.
- **Music:** could you guess the sections from the pictures alone? A hit is stronger small and sharp than as a flash
  of the whole frame. It shows in its own frame or the next, and each sound does one thing.
- **Data:** if there are figures or codes, are they true, can they be read, and does the sound move them?
- **Finish:** in the bursts, are thin lines free of steps, gradients free of bands, and all four edges clean?

## Fault checks

A failed one is a question, not a verdict: the command still exits with 0. Values are measured on the frames as
shown (display-encoded, 0 to 1), with the luminance of `frame_analysis`; 0.02 is 5 of 255. In linear light the same
number would be a much lighter grey.

Hard-edged black and white fails `HIGHLIGHT_CLIP` by design, as white is one of its two colours. A pattern that
changes on every hit at an even brightness can fail `AUDIO_LINK`. `FLASH_RATE` counts for every look, and most
where hard pictures follow each other: cut between patterns of equal brightness, and keep large white fields from
blinking. It measures the mean of the frame only, so passing it does not make a fast flicker safe for everyone.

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
| `tests/check_fixtures/ugly.py` | **0** | **0.30** | 1 | 0 | **0.02** | 31.0 | 0 |

Bold is a fail. Umbra fails `TRUE_BLACK`: its strata and lattice scenes hold almost no pixel under
0.02. Noise passes `SECTION_CONTRAST`, because every two frames of noise differ: the checks do not
replace looking.
