# Kick pulse

**Brief:** Monochrome geometry that hits on the kick and relaxes.

Nested polygons, each turned a little further than the one outside it, make one large spiral. A kick winds it tighter.

![Contact sheet of kick_pulse over `test:groove`](kick_pulse.jpg)

Code: [`projects/cookbook/kick_pulse/patch.py`](../../projects/cookbook/kick_pulse/patch.py)

```bash
oblique sheet projects.cookbook.kick_pulse.patch
oblique live projects.cookbook.kick_pulse.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `kick` | twist of the stack, line width, the bright core | A change of form reads as a hit without flashing the frame. |
| `groove` | 6 sides and 26 polygons with drums, 3 sides and 9 without | The sections differ in shape and density, not only brightness. |
| time | the twist winds slowly out and back | Something always moves between the kicks. |

`TransformModule` with a scale under 1 magnifies about its `pivot`: the stack sits off centre and leaves the frame.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Squares that wind the other way

Replace

```python
sides=lambda: 6 if beat() else 3
```

with

```python
sides=4
```

Replace

```python
3.0 + abs(1.2 * t[0] % 16 - 8) + 9.0 * f.kick
```

with

```python
-(3.0 + abs(1.2 * t[0] % 16 - 8) + 9.0 * f.kick)
```

### Centred, amber

Replace

```python
.to(TransformModule, scale=(0.72, 0.72), pivot=(0.9, 0.55))
```

with

```python
.to(TransformModule, scale=(1.0, 1.0))
```

Replace

```python
out = framed.finish(fringe=0.3)
```

with

```python
out = framed.to(PaletteModule, palette="ember").finish(fringe=0.3)
```

Add the import `from oblique.modules.effects.palette import PaletteModule`.

## Checks

`oblique check projects.cookbook.kick_pulse.patch --duration 48 --strict` passes. All hard checks of `oblique critique` pass.
