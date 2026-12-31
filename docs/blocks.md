# Building blocks

Raw parts to carve a patch from. Each one was learnt from a patch: something several of them had to
invent, or work around, before they could look like themselves. None of them is a finished look. Put two or
three together, then cut, place and time them for the piece at hand.

![Six moments of the five studies made of these blocks](blocks/studies.jpg)

## What a patch needs, and the block for it

| You want | Use | Learnt from |
| --- | --- | --- |
| Structures, wireframes, bodies, any list of lines or dots, in 3D if you like | `StrokesModule` | The geometric brief, whose tower was 36 modules, one for each edge |
| A material, a matte or a map: mist, veins, packed grains | `FieldModule` | The organic brief, which painted three pictures to have one |
| Something that grows, divides, heals or dies | `GrowthModule` | Morphogen |
| Weight and light: one lamp raking over a surface | `ReliefModule` | Umbra's silk and Morphogen's stone |
| A place to stand: a horizon, black water, reflections | `WaterModule` | Halo |
| A hit that travels, rather than a pulse that swells | `FrontsModule` | Sounding, Halo's water rings |
| A break that holds and changes with each hit | `TearModule` | The broken-signal brief and Sounding |
| One picture inside, behind or cut out of another | `MatteModule` | Patches that blended with `MULTIPLY` and saw the back shine through |
| Composition: what to look at, where it sits, how close | `FramingModule` | Seven patches that worked out negative, aspect-corrected offsets |
| The sound itself, as a picture that other blocks read | `WaveformModule` | Bits |
| Any list of numbers written down row by row, such as the spectrum | `HistoryModule` | Table |
| A picture in hard black and white bars | `BitsModule` | Bits |
| A picture as a table of figures that can be read | `FiguresModule` | Table |
| Barcodes, lattices and rings from one sum, or a raster to print a picture with | `RatioModule` | Ratio |
| Pointing at what just lit up, and reading it out | `ReadoutModule` | Table |
| Two lights that add up as light does | `CompositeOp.LIGHT` | Patches that took square roots, as `ADD` weighs the top by its alpha |
| Drops, breaks, and how long ago each hit was | `Score` | The triptych, and three patches that worked it out themselves |
| Beats and bars of the machine that plays | `BeatClock` | The Tonverk's clock ([elektron.md](elektron.md)) |
| A value that glides to its target | `Ease`, `ramp`, `breath` | Helpers that three patches wrote again |

`oblique describe ReliefModule` lists a block's values; [catalog/index.md](catalog/index.md) has the pictures.

## The studies

`projects/studies/` has one file for each idea that was rebuilt. They are there to be read and taken
apart. None is meant to be shown.

| Study | Made of | Try |
| --- | --- | --- |
| `monument` | strokes, `LIGHT` | Another list of corners: a bridge, a rib cage, a city |
| `colony` | strokes as soft bodies, displace, grain, relief, matte | `skin.level` for thinner cells, another `kind` in the plasm |
| `shore` | shapes, flow field, matte, water | Any source over the water; `water.horizon` moves the viewer |
| `skin` | growth, relief, fronts, `LIGHT` | Another `rule`, or a picture as the seed |
| `signal` | media, framing, tear | Another picture; `camera.look_at` is what it holds on to |

```bash
oblique live projects.studies.shore
oblique render projects.studies.monument --t 13 --set stone.haze=2 --output /tmp/monument.png
```

The tower takes 17 passes a frame, where the patch it was learnt from took 133. On software rendering at
640x360 a frame went from 764 ms to 104 ms.

`projects/precise/` has two studies drawn pixel by pixel, each one shader. These use the blocks that read pictures as
numbers:

| Study | Made of | Try |
| --- | --- | --- |
| `strata` | history, blur, relief, palette | `HistoryModule.cell` for finer layers; another lamp |
| `drape` | waveform, displace, relief, palette | `weight.amount`, from ruled lines to loose cloth |
| `loom` | field, bits, matte | A video for the pattern, or `FiguresModule` for the thread |
| `chart` | field, relief, figures, readout | A picture for the floor; `find="change"` for what just moved |
| `raster` | media, framing, ratio | A video for the face, or `FiguresModule` for the print |

![Strata, Drape, Loom and Chart](blocks/colour.jpg)

*`strata`, `drape`, `loom` and `chart`: the same blocks in colour.*

## Numbers, pictures and hard edges

![Two pictures, each drawn by three blocks](blocks/numbers.png)

*From the left: a picture as it is, then through `BitsModule`, `FiguresModule` and `RatioModule`. From the top: a
field and a rendered head.*

Brightness is a number here, from 0 for black to 1 for white. So the blocks come in two kinds, and any of the first
goes into any of the second:

- **What makes numbers:** `WaveformModule`, `HistoryModule`, `RatioModule(raw=True)`, and every other picture: a
  photograph, a video, a field, shapes.
- **What draws them:** `BitsModule`, `FiguresModule` and `RatioModule`. Swap one for another and the patch still runs.

`ReadoutModule` goes on top of either. Give it the numbers as `values_texture`, as it cannot read them from drawn
figures.

- **Lengths are whole pixels** of a frame 1080 high, two at 4K, so every edge is exact. From 720 lines up a unit stays
  one pixel, and a smaller frame shows less. Under that, several units share a pixel, which shows their mean: a
  preview looks grey where the full size is black and white.
- **Cells line up** when `HistoryModule`, `FiguresModule` and `ReadoutModule` have the same `cell`.
- **Keep it hard.** Return the last block without `.finish()`. `CompositeOp.DIFFERENCE` with `amount=1.0` and
  `MatteModule` with `feather=0.0` keep two hard pictures hard. What moves, turns or scales a picture softens it, so
  put `FramingModule` and the like before these blocks.
- **An ordinary picture reads dark.** Numbers are linear light. Raise `gain`, or `share` for the raster.
- **Watch for flashes.** A waveform goes black between hits; `hold` and `even` prevent that. See `FLASH_RATE` in
  [look/README.md](look/README.md).

<!-- runnable -->
```python
from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.matte import MatteModule
from oblique.modules.effects.bits import BitsModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.field import FieldModule, FieldParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)
    field = FieldModule(FieldParams(width=width, height=height, warp=0.6, scale=1.6))
    thread = field.to(BitsModule, depth=4, strips=15, column=6)  # or field.to(FiguresModule)
    dyed = field.to(PaletteModule, palette="ice", shift=lambda: f.energy).finish()
    out = dyed.to(MatteModule, matte_texture=thread, feather=0.0)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
```

## How they go together

- **Form, material, light, cut, place, colour, finish.** That order works: strokes or growth, a field for the
  surface, relief, matte, framing, palette, `.finish()`. Leave out what the piece does not need.
- **Relief takes brightness as height.** A soft input gives soft hills; a hard-edged one needs a higher
  `round_px`. A low `lamp_height` and a short `reach` leave most of the frame dark, which gives depth.
- **Matte is the way to occlude.** What it hides is gone, also where the input is transparent.
- **Place the subject off the middle** with `FramingModule(look_at=..., place=...)`, or with `center`
  on shapes and strokes. Lengths are frame heights from the middle, right and up, everywhere.
- **Give hits an age.** `FrontsModule(ages=lambda: score.kicks)` and `WaterModule(drops=lambda: score.kicks)`
  keep eight hits on their way at once.
- **Drive a speed freely.** A module that reads its clock with `self.phase("speed", t)` goes on from where it
  is when the speed changes. Multiplying time by a speed that follows the music makes the picture jump.
- **Growth has a memory.** It needs a run-up: render a late moment with `--warmup` as long as the
  time you want to see. Any bright picture is a seed, planted as
  spots; a line needs to be about 4 px thick to take.

## Your own

When a patch needs something that is not here, write it in the patch first. When a second patch needs it
too, make it a block: `oblique new module <Name> --category <category>`, and the checklist in `CLAUDE.md`.
A block has values an artist would name, works at any size, and leaves the look to the patch.

<!-- runnable -->
```python
from oblique import AudioFeatures, AudioFileInput, CompositeOp, ObliquePatch, Score
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.composition.framing import FramingModule
from oblique.modules.effects.fronts import FrontsModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.effects.relief import ReliefModule
from oblique.modules.generative.field import FieldModule, FieldParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    score = Score(AudioFeatures(audio))

    veins = FieldModule(FieldParams(width=width, height=height, kind="vein", warp=0.5, speed=0.05))
    stone = veins.to(ReliefModule, lamp=(-0.8, 0.4), lamp_height=0.2, reach=0.8)
    fronts = veins.to(FrontsModule, ages=lambda: score.kicks, center=(-0.4, 0.1))
    glow = fronts.to(PaletteModule, palette="ember")
    out = glow.mix(stone, amount=1.0, op=CompositeOp.LIGHT).to(FramingModule, zoom=1.4).finish()
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: out)
```
