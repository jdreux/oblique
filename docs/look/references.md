# Reference looks

**Ryoji Ikeda leads, with Pauric Freeman beside him.** Julien chose both on 2026-12-30: what counts is how far a single
shader can go, not a race with the best 3D. This replaces the earlier default, the dark, cinematic look
of Umbra. Max Cooper, Rendah Mag and Umbra, further down, still help where they agree.

No images are copied here. The notes are in our own words, from pages that are mostly text about the work.
Take the way of working, not the pieces: a patch should never be a copy of one.

## Ryoji Ikeda

What the sources say:

- **Data made visible.** *test pattern* turns any data, such as text, sound, photos or film, into barcodes and patterns of
  0 and 1. In the installations a program converts the sound signal as it plays, so picture and sound are tightly in
  step. [Forma](https://www.forma.org.uk/projects/test-pattern)
- **The limit as subject.** It is meant to test what devices can show and people can perceive, with images that at
  points run at hundreds of frames a second. [YCAM](https://special.ycam.jp/datamatics/en/testpattern.html)
- **Every pixel is placed.** In *data.tron* each single pixel is worked out by a mathematical principle.
  [Forma](https://forma.org.uk/projects/datamatics/data-tron)
- **Black and white, colour rarely.** Mostly white on black with short reversals, and a little red or blue. In *datamatics*
  a red cross-hatch belongs to high peeps and a shift of planes to the bass hum: each sound has its own mark.
  [RealTime](https://www.realtime.org.au/?p=20295)
- **It opens slowly.** The same review has it begin as flat streams of dashes, become turning lines that span a space in
  the second half, and end in ruptures.
- **Very small and very large.** The works range from microfilm behind a magnifying glass to a screen that towers over
  the viewer, and fast frames stand against slower, more lyrical movement.
  [Domus](https://domusweb.it/en/art/2012/10/26/ryoji-ikeda-a-survey.amp.html)

## Pauric Freeman

Freeman makes audiovisual performances where a modular synthesiser drives generative systems in real time. From
[an interview](https://derivative.ca/community-post/pauric-freeman-working-sound-image-input-devices-and-human-perception/65814):

- The signal for each job is picked with care: a waveform and a gate give very different pictures. So does Oblique's
  choice between samples, spectrum and hits.
- Sound and picture are separate things that the viewer has to believe are one. How far that belief can be
  stretched is part of the work.
- Theme first, then sound, then a loose structure in sections, then the picture.
- Motion, repetition and punctuation are recurring interests.

The sources found describe the method and hardly the look. That the name stands for strict geometry here is our reading,
to be checked with Julien.

## How to work in this look

| Take | In a patch |
| --- | --- |
| One rule | Say it in a sentence before writing the shader. "A sum in every cell, lit where the remainder is small." |
| Whole pixels | Lengths in units of one pixel up to 1080 lines, two at 4K. Integer arithmetic, no `smoothstep`. Smooth only slanted edges, by one pixel. `projects/precise/pixel.glsl` |
| Grey by density | Solid, coarse, fine: three densities in a frame give it depth. Dim a mark only when brightness is data. |
| Hierarchy | Dense everywhere is wallpaper. Give one part ten times the scale of the rest, or let the rule itself make a large form. |
| Lock | Change on the frame of the hit, by a step or a cut. Then hold still, so that the next one shows. No slow fades on hits. |
| One sound, one mark | Kick, click and tone each do one thing, and always the same. |
| Real data | Figures are levels, times, counts. If they can be read, they should be true. |
| Sections | Change the size of the mark or the rule's one number. The rest is the drums stopping. |
| One accent | Red for the one thing being pointed at, at least 2 px wide, as video stores colour at half size. |
| Eyes | Cut between patterns of about equal brightness. See `FLASH_RATE` in [README.md](README.md). |
| Finish | None. White is 1.0 and black is 0. See [colour.md](../colour.md). |

Not wanted: glow, haze, lens effects, film lighting, imitated materials, 3D for show, random digits as decoration,
rainbow colour, everything pulsing on every kick.

## Also useful

Umbra was the first reference, and Julien named the other two on 2026-12-29. They come second to the two above.

### Umbra

`projects/umbra` in this repository. See it with `oblique sheet projects.umbra.patch`.

Dark, high in contrast, cinematic. A black sun with fine fibres of burning light streaming off it;
slow sheets of blue strata when the drums stop; a lattice of bright grains pulled into vortices. One
family of colour per scene, with white-hot cores. The detail is hair-fine but serves one large form.
Kicks push light out from the form, and a new section changes the whole scene.

### Max Cooper: shows and videos

- One simple rule repeated until it becomes vast: straight lines that move in cycles and make moiré
  patterns, and voids that turn into waves and cones, with parallax that suggests endless depth.
  ["Void", Jessica In](https://vimeo.com/377562895)
- One animated line copied with offsets in time, so that flat drawing reads as depth, in black,
  white and yellow only. [Vice on a minimalist line video](https://www.vice.com/en/article/max-cooper-minimalist-3d-lines-music-video/)
- Black and white drawings of mathematics, then chapters in colour with cells and simple organisms.
  The chapters look different from each other. [Resolume on the show](https://www.resolume.com/blog/16844)
- A ball of cells that multiplies and changes over a whole track.
  ["Seething", Andy Lomas](https://www.dezeen.com/?p=491156)
- Infinite tilings and branching, where picture and music share a structure.
  [Ableton on composing infinity](https://www.ableton.com/en/blog/composing-infinity-max-cooper-his-new-album/)

To take from it: an idea you can say in one sentence, repetition that evolves slowly, depth from
layers, colour as a decision, and a build over minutes instead of an effect per beat.

### Rendah Mag: work it has featured

Rendah Mag is a magazine on underground and experimental arts, not one artist. Its issues cover
generative systems, light installations and real-time audiovisual work
([issue 013](https://rendahmag.com/product/rendah-mag-issue-013)).

- Visuals that answer frequency, loudness and texture, with glitch set against an eerie calm: a bass
  pulse sends a ripple, high glitches break the screen up. Contrast and pacing are tuned for a large
  screen. ["BLCK SUN", AMIANGELIKA & 1100](https://rendahmag.com/article/blck-sun-amiangelika-1100)
- Beams of red light in darkness: geometry made only of thin lines and their timing.
  ["intangible #form", Shohei Fujimoto](https://www.signalfestival.com/?p=5938)
- Forms driven by data, and decaying cinematic worlds.
  [Issue 014](https://coloursmayvary.com/products/rendah-magazine-014)

To take from it: restraint and tension, near-monochrome with one accent, precise thin light on black,
stillness used on purpose and then a sharp event, digital texture that is deliberate and never messy.

## What they share, and where the rubric uses it

| Shared trait | Rubric |
| --- | --- |
| One idea that generates the picture | Composition: the form or rule can be named in a few words |
| Fine detail inside a large simple order | Composition 5, and the trap "even texture is not composition" |
| Black as a material, grey by density | Tonal range 5; the check `TRUE_BLACK` |
| Black and white, at most one accent | Colour 5; the check `HUE_FAMILIES` |
| Hold, then cut on the hit | Motion 5 and music 5; the trap "everything pulsing at once" |
| Sections that look different, like chapters | Music 5; the check `SECTION_CONTRAST` |
| Stillness on purpose | Rule 7, and how to score music without drums |
| Exact edges | Finish 5; the trap "effects in place of an idea" |
