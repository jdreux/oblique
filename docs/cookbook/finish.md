# Finish

**Brief:** The same source without and with bloom and grade, side by side.

Left: the module's linear light, shown as it is. Right: `BloomModule` then `GradeModule`, which is what `.finish()` does.

![Contact sheet of finish over `test:groove`](finish.jpg)

Code: [`projects/cookbook/finish/patch.py`](../../projects/cookbook/finish/patch.py)

```bash
oblique sheet projects.cookbook.finish.patch
oblique live projects.cookbook.finish.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `kick` | size and lobes of the surface, exposure of the finished half | Shows exposure reacting to a hit. |
| `groove` | 5 lobes with drums, 3 without | Another form in the break. |
| `bass` | depth of the surface | Slow change. |

The split is two multiplies by an opaque black and white picture and an add. In a real patch just end with `picture.finish()`.

## Two variations

Each is an edit to `patch.py`, tried as written.

### A softer, film-like finish

Replace

```python
0.35 * f.kick, fringe=0.4
```

with

```python
0.35 * f.kick, fringe=1.2, grain=0.8
```

### Cyan light

Replace

```python
["#7a2400", "#ffb13b", "#fff6e0"]
```

with

```python
["#00303a", "#19c3c9", "#eafffd"]
```

## Checks

`oblique check projects.cookbook.finish.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.15 (at least 0.25). The surface turns all the time, which outweighs what a kick does to it.
