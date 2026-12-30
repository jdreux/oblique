# Look rubric

How to score what a patch looks like, from 1 to 5 on six criteria. It is written for a vision model
or a person who has a contact sheet and two bursts, as `oblique critique` makes them.

## What you have

- **Contact sheet**: 24 frames spread over the whole piece, 6 to a row, in reading order, with the
  time in each corner. The strip under each row is the sound: grey is loudness, an orange tick is a
  kick, a white triangle is the time of a cell. No ticks means no drums.
- **Two bursts**: 8 consecutive frames each, 4 to a row, about a quarter of a second in all. They
  start on a kick if there are kicks. These are the largest pictures: judge detail here.

The labels, thin borders and sound strips are not part of the patch.

## How to score

1. Look at every image before you score. For each criterion, name to yourself the cells you rely on.
2. Score what is seen, not what was probably meant, and not how hard it was to make.
3. Start from the anchors. Give 5 when the 5 text is true of the piece, 3 when the 3 text is, 1 when
   the 1 text is, and 2 or 4 when it lies between two of them.
4. Use the whole scale. 3 is competent and unremarkable. Bad work gets 1s; do not lift it to be kind.
5. Score the typical cell, not the best one. One good frame does not lift a score. If a quarter of
   the cells or more fail a criterion, it cannot get more than 3.
6. Score each criterion alone. Lovely colour does not improve the motion.
7. Judge a patch as what it sets out to be. Oblique has a look of its own, described next, and a patch
   without another brief is judged by it. A brief or an artist who asks for something else comes first.
   Quiet is not dull: ask if it is deliberate and precise.

## The look

Ryoji Ikeda leads, with Pauric Freeman beside him: precise, modern, high resolution, and no more than one
shader needs to be. In practice:

- Black and white. Grey comes from how dense the marks are, not from dimming them. At most one accent, used
  for one job.
- Hard edges, whole pixels, no glow. Fine marks in great number, held by one large order.
- One rule makes the whole picture, and it can be said in a sentence.
- The picture is made of the sound or of numbers, and changes on the very frame of a hit, by a cut or a step.
- Flat, and honest about it. Where there is depth, it comes from lines and repetition.

Not this look: film lighting, lens effects, haze, fire and smoke, surfaces that imitate a material, 3D objects on
show, a soft glow round everything.

A patch is **good** when its mean is at least 3.5 and no criterion is under 3, and **excellent** when
its mean is also at least 4.3.

## Criteria

### Composition (`composition`)

Look at: the sheet with half-closed eyes, then three or four single cells.

- **5** In most cells you can name the one form, structure or rule in a few words, and it still reads when
  the cell is small. Fine detail serves that form. The empty or quiet space has a job: it frames,
  separates or gives scale. An even field counts when it has a visible order, such as rows that bend
  or lines that drift out of step.
- **3** There is a main subject, but it is only placed there: centred on nothing, or at one size and
  distance throughout, or sharing the frame with things that do not belong to it.
- **1** There is nothing to look at first: the same texture from edge to edge, or a pile of layers.

### Tonal range (`tonal_range`)

Look at: the darkest and the brightest parts of cells from each row.

- **5** Black is really black and is used as a material, and white is really white. The steps between them are
  made on purpose: by the density of hard marks, from solid through coarse to fine, or in a softer piece by
  light that falls off, with the brightest part small and where the eye should go. For a piece that is
  bright on purpose: the same control the other way round.
- **3** Both ends are there but loose: blacks lifted to grey in some sections, whites that never get past
  grey, highlights that spread into shapeless white patches, or one density of marks throughout.
- **1** One flat level: a grey haze over everything, or most of the frame blown out, or so dark that
  most cells show nothing.

### Colour (`colour`)

Look at: the whole sheet for the palette, then neighbouring cells for how it changes.

- **5** Few hues, clearly chosen: black and white alone, one family, or up to three across the
  sections with at most one accent at a time. Each change of colour marks something.
- **3** Pleasant but unplanned: a hue that wanders with no reason, an accent that competes with the
  main colour, or the plain default colours of a tool.
- **1** Clashing or random: rainbow cycling, fully saturated colour everywhere, or muddy mixes.

### Motion (`motion`)

Look at: the bursts for how one frame leads to the next, and neighbouring cells for slow change.

- **5** In a burst, forms move along paths you can follow, with a clear direction or growth, or they hold still
  and then cut or step to a new state that follows from the last by a rule you can see. Across
  the sheet the picture develops: cells 2 seconds apart are related, cells 20 seconds apart are not
  the same. In a slow piece the burst may hardly change, if the sheet shows it travel far.
- **3** It moves, but only by one mechanism, such as a steady spin, scroll or pulse, and the end of
  the sheet could be swapped with the start. Or large parts of the picture stay still for no reason.
- **1** It does not move, or it jumps without cause: frames of a burst have nothing to do with each other, and
  no hit or rule explains it.

### Music (`music`)

Look at: the strips against the cells above them, and the first three frames of each burst.

- **5** You could guess the sections from the pictures alone: with and without drums they differ in
  form or density, not just in brightness. A kick makes a sharp change in the first or second frame of the
  burst: in part of the picture, which has faded or moved on by the end, or a cut of the whole pattern to
  another of about the same brightness. Different sounds do different things. The loud parts carry more
  than the quiet ones.
- **3** One of these works: either hits show or sections differ. Or everything pulses at once on
  every kick, which reads as a hit but wears out.
- **1** The picture would be the same under any music.

Without drums, or without sound at all, leave the kicks out. Ask if the picture has phrasing of its
own: 5 when it builds, rests or turns at moments you can point to; 3 when it changes evenly; 1 when
the first cell and the last are the same thing.

### Finish (`finish`)

Look at: the bursts, close up: thin lines, soft gradients and all four edges of the frame.

- **5** It looks made for a large screen: edges are exact, thin lines are even in width and full in brightness,
  slanted ones have no steps, small marks can be told apart, and the borders are clean. Where a piece has
  gradients they are smooth. Grain or glitch is fine when it is even and deliberate.
- **3** Mostly clean, with a flaw you find when you look for it: jagged or uneven lines, fine lines gone grey,
  glow that softens what should be sharp, bands in a gradient, smearing at an edge. Or clean but bare, like a
  test render.
- **1** Broken at first sight: heavy aliasing, blocks, bands, clipped areas with hard borders, seams,
  or raw noise.

## Common traps

- **Even texture is not composition.** Detail everywhere is the same as detail nowhere: 2 at most for
  composition, unless the field has an order you can describe.
- **Default primitives.** A plain cube, circle or grid with one line width and no rule behind it is a
  test render: 3 at most for finish, however sharp. The same shape made of a thousand marks, or bent by a rule, is
  another matter.
- **Effects in place of an idea.** Bloom, fringe, vignette, grain and fake lighting on a simple shape do not make it
  richer. If the piece would be weaker without them, composition gets 3 at most.
- **Data as wallpaper.** Random figures and barcodes that stand for nothing and follow nothing are texture.
  Ask what they are figures of, and whether the sound moves them.
- **Things on top of things.** Two pictures blended are not one idea. If they ignore each other,
  composition gets 2 at most.
- **Everything pulsing at once.** A flash of the whole frame on each kick is 3 at most for music.
- **Grey haze.** Bloom and feedback lift the blacks. If the empty parts are grey, tonal range gets 3
  at most.
- **One pretty frame.** If all rows of the sheet look the same, motion and music pay for it, however
  good the frame is.
- **Busy is not rich.** Many effects do not add up to a high score. Restraint does not cost points.

## Fixes

Name at most three, the most useful first. Say what you see and where ("the cells from 0:33 on are
pink haze between the grains"), then one change to the patch ("lower `grade.bloom` in the second
drop"). Do not suggest making the patch into a different piece.

## Worked examples

`oblique critique` leaves this section out of the packet, so that a judge of these patches is not told
the answer. They were scored by the rubric as it was before Ikeda's look came to lead it on 2026-12-30, and Umbra was made for the
dark, cinematic look that led it then. Read them as examples of how to give reasons, not as the bar for a new patch.
The scores are the median of three passes (one for the middling patch) by a Claude Code
agent session that read the packet's images on 2026-12-29, before this section was written. They are
not from the API, and Julien has not confirmed them.

**Umbra** (`projects.umbra.patch`): mean 3.83, good.

| Criterion | Score | Why |
| --- | --- | --- |
| Composition | 4 | The black sun (0:09 to 0:22) is a 5: one form, readable at any size. The grains from 0:33 fill the frame to the edges. |
| Tonal range | 3 | Deep in the corona, but in the last 7 cells the gaps between the grains are pinkish grey, and that is over a quarter of the sheet. |
| Colour | 4 | Blue without drums, ember with them, and a short violet crossing. The dusty pink at the end is less sure. |
| Motion | 4 | Fibres can be followed from frame to frame, and the piece travels far. The two blue passages are much alike. |
| Music | 4 | The sections could be guessed from the pictures. On a kick a ring of ticks lights up and the disc swells and shrinks. But the quiet intro is as dense as the drops. |
| Finish | 4 | Hair-fine and smooth. The grains stop at a hard dark margin. |

**A middling patch** (`projects.demo.demo_rotating_cube`): mean 2.83, not good.

| Criterion | Score | Why |
| --- | --- | --- |
| Composition | 3 | A clear subject, centred at one size throughout, with a cube around it that has little to do with it. |
| Tonal range | 4 | Real black, light kept to the rims, a few flat white petals. |
| Colour | 3 | Pink, lilac and pale blue come and go without marking anything. |
| Motion | 2 | One mechanism, a turn; in the second burst it turns so far per frame that it flickers. |
| Music | 2 | The breakdown and the drops show the same object. |
| Finish | 3 | Crisp and lit, with broken and speckled contour lines. |

**A bad patch** (`tests/check_fixtures/ugly.py`, clipped magenta noise): mean 1.17, not good.
1 for everything but colour, which gets 2: at least it is one hue.
