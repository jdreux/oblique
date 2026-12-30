# Precise

Four studies in black and white, with hard edges, dense detail and the picture locked to the sound. Each is one
shader drawn in one pass, without bloom, grain or grading.

| Study | The idea | What the sound does |
| --- | --- | --- |
| `bits` | The samples of the sound, written out in binary, one to a column | Everything: nothing else is drawn |
| `ratio` | One whole-number sum in every cell, lit where the remainder is small | A click adds one to the sum, a kick takes another fraction |
| `shift` | One ruling of lines, turned a step further in each of a nest of squares | A kick turns them, the spectrum sets the weight of the lines |
| `table` | The spectrum as a table of figures that can be read | It is what the table says; a kick reads out the loudest cell |

```bash
oblique live projects.precise.bits --width 1920 --height 1080
PRECISE_TRACK=/path/to/track.wav oblique live projects.precise.table
PRECISE_DEVICE=Digitakt oblique live projects.precise.shift
```

**Judge them at full size.** Lengths are whole pixels, one to a unit up to 1080 lines and two at 4K (`pixel.glsl`).
In a smaller window you see fewer cells, as sharp as before. A picture that is scaled, or a compressed video, turns
the finest lines grey.

`track.py` makes the sound: 38 seconds of sines, clicks and noise at 112.5 BPM, where a sixteenth is exactly 8
frames at 60 fps. The scenes follow the kicks and not the clock, so other music works too.

`oblique critique` fails them on `HIGHLIGHT_CLIP`, as white is one of the two colours here. `ratio` and `table` also
fail `AUDIO_LINK`: they step on every hit at an even brightness, which a measure of overall change does not see.
Large white fields never blink on the beat: `FLASH_RATE` stays within its limit of 3 swings a second.

What they taught is in the library as blocks, which draw Bits and Ratio again to the pixel: see
[Numbers, pictures and hard edges](../../docs/blocks.md#numbers-pictures-and-hard-edges).
