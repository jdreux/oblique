# Working from a direction

The look of a patch comes from the artist. This page says how to turn a direction into decisions, and which
techniques suit which kind of picture. It names no artist and sets no default.

## From words or references to a patch

1. **Ask what matters in it.** A reference can stand for its pace, its density, its light or its mood. Ask which.
2. **Put it in plain terms**: form, space, movement, tone, colour, and what each sound does. Those terms are the brief.
3. **Take the way of working, never the piece.** A patch must not rebuild an existing work, its layout or its
   signature motif, also when the reference is named. If a draft comes close to one, say so and change the idea.
4. **Find a rule of its own.** Say in one sentence what makes the picture. "A sum in every cell, lit where the
   remainder is small." "Fibres that follow a slow whirl and flare on the kick."
5. **Do not fill a gap with a habit.** Without a direction, ask for one. If you cannot, choose what suits this sound and
   say what you chose.

## In any look

| Quality | In a patch |
| --- | --- |
| Clarity | One form, order or rule leads. Give one part ten times the scale of the rest, or let the rule itself make a large form. |
| Precision | Every edge, soft or hard, is as sharp as it means to be. Check a frame at full size. |
| Contrast | Decide what is darkest and what is brightest, and keep both for where they count. |
| Rhythm | Hold, then change. A picture that never rests cannot show a hit. |
| Sync | A hit shows in its own frame or the next. Each sound does one thing, and always the same. |
| Sections | They differ in form, density or scale, not only in brightness. |
| Legibility | Figures and data are true and can be read. Small marks can be told apart from the back of a room. |
| Colour | Few hues, each with a job. An accent is for one thing at a time. |
| Eyes | Cut between pictures of about equal brightness. See `FLASH_RATE` in [README.md](README.md). |

## Techniques by kind of picture

**Hard-edged and flat.** Lengths in units of one pixel up to 1080 lines, two at 4K. Integer arithmetic, no
`smoothstep`; smooth only slanted edges, by one pixel. Make grey by density: solid, coarse, fine. Thin coloured lines
are at least 2 px wide, as video stores colour at half size. No `.finish()`: white is 1.0 and black is 0
([colour.md](../colour.md)). See `projects/precise/`.

**Soft and lit.** Light falls off, and the brightest part is small and where the eye should go. Keep empty parts black
under bloom and feedback. End with `.finish()`, whose dither hides bands. See `projects/umbra/`.

**Lines and depth.** Haze, thinner lines and overlap give distance; repetition with an offset in time or angle makes flat
drawing read as space. See `projects/studies/monument.py`.

**Grown or flowing.** One slow process carries the piece, and hits disturb it. Give it a run-up, and let it travel
far between sections. See `projects/studies/skin.py`.

**Broken up.** Hold the picture whole between the breaks, so that a break is an event. See
`projects/studies/signal.py`.

## Where the rubric uses it

| Trait | Rubric |
| --- | --- |
| One idea that generates the picture | Composition: the form or rule can be named in a few words |
| Detail inside a larger order | Composition 5, and the trap "even texture is not composition" |
| Tones used on purpose | Tonal range 5; the check `TRUE_BLACK` |
| Few hues, each with a job | Colour 5; the check `HUE_FAMILIES` |
| Hold, then change on the hit | Motion 5 and music 5; the trap "everything pulsing at once" |
| Sections that look different | Music 5; the check `SECTION_CONTRAST` |
| Stillness on purpose | Rule 7, and how to score music without drums |
| Exact edges | Finish 5; the trap "effects in place of an idea" |
