# Spectrum as terrain

**Brief:** Thin horizontal rules lifted into a mountain by the music's spectrum.

The spectrum is never shown. Blurred and painted green it is a height map for `DisplaceModule`, which pushes lines up.

![Contact sheet of spectrum over `test:groove`](spectrum.jpg)

Code: [`projects/cookbook/spectrum/patch.py`](../../projects/cookbook/spectrum/patch.py)

```bash
oblique sheet projects.cookbook.spectrum.patch
oblique live projects.cookbook.spectrum.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| spectrum (`FFTBands`) | the height of the ridge, low notes in the middle | The display is the shape itself. |
| `kick` | height, line width and brightness | The mountain jumps. |
| `groove` | 28 close rules with drums, 12 wide ones without | Density marks the sections. |

In a map, green moves the picture up or down and red sideways, so a palette of `#00ff00` makes a purely vertical map.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Ember ridges, peaks at the edges

Delete the line `heights = heights.to(SymmetryModule, segments=1)`.

Replace

```python
heights = heights.to(TransformModule, scale=(0.7, 1.2), pivot=(0.5, 0.0), translate=(-0.5, 0.0))
```

with

```python
heights = heights.to(TransformModule, scale=(0.36, 1.2), pivot=(0.0, 0.0)).to(SymmetryModule, mode="mirror_x")
```

Replace

```python
["#0b2a52", "#57b8d8", "#f4fbff"]
```

with

```python
"ember"
```

### Mirrored: the ridges close into a lens

Replace

```python
set_low = land.to(TransformModule, angle=-4.0, translate=(0.0, 0.12))
```

with

```python
set_low = land.to(SymmetryModule, mode="mirror_y")
```

## Checks

`oblique check projects.cookbook.spectrum.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.15 (at least 0.25). The ridge moves all the time with the spectrum, and the measure follows rises of loudness only.
