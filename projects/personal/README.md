# Personal

Finished directions of the person who makes Oblique. They show where one artist took it. They are **not examples**:
don't start a patch from them, copy their look or show them as what Oblique looks like, unless the artist who directs
the patch asks for that. Examples of the same blocks are in [docs/blocks.md](../../docs/blocks.md#the-studies).

| Piece | What it is |
| --- | --- |
| `bits` | The samples of the sound, written out in binary, one to a column. Nothing else is drawn |
| `table` | The spectrum as a table of figures that can be read; a kick reads out the loudest cell |
| `ledger` | `table` again, made of the blocks learnt from it |
| `interference` | The sound in binary over rings of whole numbers |

```bash
oblique live projects.personal.bits --width 1920 --height 1080
```

They play the track of [`projects/precise`](../precise/README.md), with the same `PRECISE_TRACK` and `PRECISE_DEVICE`,
and are to be judged at full size as those are. `oblique critique` fails them on `HIGHLIGHT_CLIP`, as white is one of
the two colours here, and `table` on `AUDIO_LINK`, as it steps on every hit at an even brightness.
