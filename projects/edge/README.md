# Edge

The main demo. One slanted line, as in Oblique's icon, and light that falls away from it. Each scene prints that same
light with another module, in hard black and white.

```bash
oblique live projects.edge.patch --width 1920 --height 1080
oblique live projects.edge.patch --width 1920 --height 1080 --audio device:syntakt   # or any Elektron machine
oblique live projects.edge.patch --audio /path/to/track.wav
```

With a machine plugged in, **Use its sound** on the [map](../../docs/elektron.md#on-any-patch-from-the-map) does the same.

## The scenes

| Scene | The light is printed by | Pattern |
| --- | --- | --- |
| `line` | Points, close to the line. It stands alone while the drums rest, and the light grows back | `A01` |
| `points` | Points that are on or off, as in the icon | `A02` |
| `sums` | `RatioModule`: whole-number sums that fall into rings and lattices | `A03` |
| `bits` | `BitsModule`: its brightness in binary | `A04` |
| `figures` | `FiguresModule`, with the spectrum from `HistoryModule`; `ReadoutModule` reads out a cell at each kick | `A05` |
| `all` | All four, each behind a line of its own | `A06` |

By itself it changes every 16 kicks (32 for `all`), and goes on to the next scene after a rest. Once you choose a scene, by
a pattern of the machine, on the page or with `oblique ctl scene.go name=bits`, it stays until you choose another.
Saving the patch file starts it again.

## What each track does

| Name | Track | What you see |
| --- | --- | --- |
| `kick` | 1 | A front leaves the line and crosses the light. It also counts the scenes |
| `snare` | 2 | The line turns to its next slant |
| `hats` | 3 | Rows of points light up; the sums take a step |
| `perc` | 4 | The light tears into slabs |
| `bass` | 5 | The light reaches further from the line |
| `tone` | 6 | Mist in the light |

Your pattern has them elsewhere? Change `TRACKS` at the top of `patch.py`. When only a stereo mix arrives, as from a file or a
machine on `USB AUDIO/MIDI`, the kick, hats, bass and middle of that mix play the parts. How to set up a machine is in
[docs/elektron.md](../../docs/elektron.md). **It has not been tried on a real machine yet.**

## Play it

`oblique ctl midi.learn key=light.reach`, then turn a knob. Worth riding:

| Value | What it does |
| --- | --- |
| `light.reach` | How far the light falls. It multiplies what the bass does, from 0 to 2 |
| `fronts.intensity`, `fronts.speed` | Light and speed of the kick's fronts |
| `tear.amount` | How far the slabs slip, times 0 to 2 |
| `points.size`, `points.strike` | Size of a point; how bright the hats are, times 0 to 2 |
| `sums.share`, `bits.depth`, `bits.strips` | Density of the sums; rows of bits, and how often they repeat |

## How it is built

`LineModule` in `modules.py` draws the line as numbers: its light, the distance from it, and its two sides. The light goes through
`FieldModule`, `FrontsModule`, `TearModule` and `FramingModule`, then into a print, and `MatteModule` cuts the print off at
the line. Any block that reads a picture as numbers can take the place of a print. `PointsModule`, also in `modules.py`, is
the only print that is not in the library.

`track.py` makes the sound on first use: a recording with all twelve inputs of a Digitakt, so that the patch hears its own
track as it hears a machine. Lengths are whole pixels at 1080 lines, so judge it in full screen; `oblique critique` fails it on
`HIGHLIGHT_CLIP`, as white is one of its two colours.
