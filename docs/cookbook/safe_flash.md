# Safe flash

**Brief:** Hard white flashes that stay inside the flash-rate limit.

Flash a small area, and gate the flashes: `flash()` in the patch lets every second kick through.

![Contact sheet of safe_flash over `test:groove`](safe_flash.jpg)

Code: [`projects/cookbook/safe_flash/patch.py`](../../projects/cookbook/safe_flash/patch.py)

```bash
oblique sheet projects.cookbook.safe_flash.patch
oblique live projects.cookbook.safe_flash.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `kick_count`, `kick` | `flash()`: a wide slit of light, on every second kick | At most one flash per 0.36 s, about one a second here. The limit is three. |
| `kick` | a slight thickening of the comb on every kick | Hits still read between flashes. |
| `kick_count` | height of the comb | Form changes in steps. |
| `groove` | a short dense comb with drums, long wide strata without | The sections differ. |

The gate is computed from the audio alone, so it is the same at 30, 60 or 120 fps. A gate that remembers the time of the last frame it flashed is not.

## Two variations

Each is an edit to `patch.py`, tried as written.

### One flash in every four kicks

Replace

```python
if f.kick_count % 2 == 1 else 0.0
```

with

```python
if f.kick_count % 4 == 1 else 0.0
```

### A circle for the slit

Replace

```python
shape="line",
count=1,
radius=1.2,
```

with

```python
shape="ring",
count=1,
radius=0.36,
```

## Checks

`oblique check projects.cookbook.safe_flash.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.09 (at least 0.25). Flashing only every second kick is what keeps it safe, and what the measure penalises.
