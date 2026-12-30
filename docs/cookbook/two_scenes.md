# Two scenes

**Brief:** Black and white interference that changes completely when the drums come in.

Two slightly different line fields, blended with `DIFFERENCE`, make moire. The tick returns one scene or the other.

![Contact sheet of two_scenes over `test:groove`](two_scenes.jpg)

Code: [`projects/cookbook/two_scenes/patch.py`](../../projects/cookbook/two_scenes/patch.py)

```bash
oblique sheet projects.cookbook.two_scenes.patch
oblique live projects.cookbook.two_scenes.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `groove` | which scene is returned | A hard cut at each section. |
| `kick` | height of the band of rules | A jump in size, with little change of overall brightness. |
| time | distance between the ring centres, spacing of one ruling, tilt of the band | The moire travels without anything moving fast. |

`MULTIPLY` does not intersect two generators on black: where the top picture is transparent, a blend shows the bottom one.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Finer interference in the calm scene

Replace

```python
rings("far", 0.0133)
```

with

```python
rings("far", 0.0142)
```

### A level, steady band

Replace

```python
rotation=lambda: 90.0 - 14.0 * math.cos(now[0] / 9),
```

with

```python
rotation=90.0,
```

## Checks

`oblique check projects.cookbook.two_scenes.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.11 (at least 0.25). Fine moire changes many pixels on every frame, whatever the music does.
