# Palette shift

**Brief:** A horizon of light whose colour tells which part of the music this is.

A large ring mostly below the frame, thin shells above it, and one palette per section.

![Contact sheet of palette_shift over `test:groove`](palette_shift.jpg)

Code: [`projects/cookbook/palette_shift/patch.py`](../../projects/cookbook/palette_shift/patch.py)

```bash
oblique sheet projects.cookbook.palette_shift.patch
oblique live projects.cookbook.palette_shift.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `section` | the palette: blue, amber, violet, bone | Colour changes only when the music changes. |
| `groove` | 12 close shells with drums, 5 wide ones without | Density as well as colour. |
| `kick` | width and brightness of the rim | The hit stays on the one focal line. |
| `energy`, `mid`, time | shells brighten and bend; the horizon rises over 45 s | Slow change. |

`section` counts from what was heard, so a single frame far into the track can show another palette than the sheet.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Named palettes instead of your own

Replace

```python
palette=lambda: WORLDS[f.section % 4]
```

with

```python
palette=lambda: ["ice", "ember", "ultraviolet", "bone"][f.section % 4]
```

### A higher, smaller planet

Replace

```python
scale=(0.55, 0.55),
pivot=(0.66, 1.0),
```

with

```python
scale=(0.75, 0.75),
pivot=(0.5, 1.0),
```

## Checks

`oblique check projects.cookbook.palette_shift.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.17 (at least 0.25). The kick lights a thin rim: small in area, which is the point.
