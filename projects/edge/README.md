# Edge

The main demo. One slanted line, as in Oblique's icon, and light that falls away from it. Each scene prints that same
light with another module, in hard black and white.

```bash
oblique live projects.edge.patch --width 1920 --height 1080
oblique live projects.edge.patch --width 1920 --height 1080 --audio device:tonverk   # or any Elektron machine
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

| Name | Track | Sound | What you see |
| --- | --- | --- | --- |
| `kick` | 1 | Kick | A front leaves the line and crosses the light. Every 8 kicks the line turns, and the kicks count the scenes |
| `hat` | 2 | Hi-hat | Rows of points light up; the sums take a step |
| `rim` | 3 | Glitchy rim with a delay | The light tears into slabs. Each echo tears it again, as far as it is loud |
| `tom` | 4 | Low, quiet tom | The line is pushed aside a little, and comes back |
| `drone` | 5 | Drone loop | The light reaches as far as the drone is loud, and the line leans slowly back and forth while it sounds |
| `texture` | 6 | Glitchy texture | Veins of light hang in the dark away from the line, and change while it sounds |
| `string` | 7 | Held tone | Fine lines on the dark side, one for each partial: low ones near the line, thicker when louder, swinging |
| `fx` | 8 | Effects | Blocks along the line change sides |

Your pattern has them elsewhere? Change `TRACKS` at the top of `patch.py`. When only a stereo mix arrives, as from a file or a
machine on `USB AUDIO/MIDI`, the kick, hats, bass, middle and highs of that mix play the parts, and the tom and the effects
rest. It takes four even kicks to be sure of the drums then. How to set up a machine is in
[docs/elektron.md](../../docs/elektron.md). **This layout has not been tried on a real machine yet.**

## Play it

`oblique ctl midi.learn key=light.reach`, then turn a knob. Worth riding:

| Value | What it does |
| --- | --- |
| `light.reach` | How far the light falls. It multiplies what the drone does, from 0 to 2 |
| `fronts.intensity`, `fronts.speed` | Light and speed of the kick's fronts |
| `tear.amount` | How far the slabs slip, times 0 to 2 |
| `mist.intensity` | Brightness of the texture's veins, times 0 to 2 |
| `all_cut.string`, `all_cut.breaks` | Width of the strings; how many blocks change sides. Each scene has its own: `points_cut`, `sums_cut` |
| `points.size`, `points.strike` | Size of a point; how bright the hats are, times 0 to 2 |
| `sums.share`, `bits.depth`, `bits.strips` | Density of the sums; rows of bits, and how often they repeat |

## How it is built

`LineModule` in `modules.py` draws the line as numbers: its light, and the distance from it. The light goes through
`FieldModule`, `FrontsModule`, `TearModule` and `FramingModule`, then into a print, and `CutModule` cuts the print off at the
line. It does that in one pass for all four prints of `all`, and draws the strings and the blocks as well. Any block that reads a
picture as numbers can take the place of a print. `LineModule`, `PointsModule` and `CutModule` are the patch's own; the rest is
in the library.

`track.py` makes the sound on first use: a recording with all twelve inputs of a Digitakt, so that the patch hears its own
track as it hears a machine. Lengths are whole pixels at 1080 lines, so judge it in full screen; `oblique critique` fails it on
`HIGHLIGHT_CLIP`, as white is one of its two colours.
