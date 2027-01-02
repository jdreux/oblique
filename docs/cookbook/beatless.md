# Beatless

**Brief:** A slow sea of fine strata for music without drums.

Thin lines under two warps of different sizes. Nothing follows a beat.

![Contact sheet of beatless over its own audio](beatless.jpg)

Code: [`projects/cookbook/beatless/patch.py`](../../projects/cookbook/beatless/patch.py)

```bash
oblique sheet projects.cookbook.beatless.patch
oblique live projects.cookbook.beatless.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `energy` | line spacing, brightness and depth of the long swell | The picture breathes with the chord. |
| `mid` | depth of the small eddies | Upper notes add detail. |
| time | both warps drift | It is never still. |

`drone.ogg` is a 40 s chord with swells and no percussion, made for this recipe. `check`, `critique` use `test:groove` by default: add `--audio patch` to judge it with its own sound.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Dawn colours

Replace

```python
["#101a3c", "#4f7f9e", "#eef2e8"]
```

with

```python
["#2a0f2e", "#c4634a", "#ffe9c4"]
```

### Upright curtains

Replace

```python
sea = eddies.to(TransformModule, translate=(0.0, 0.17))
```

with

```python
sea = eddies.to(TransformModule, angle=90.0)
```

## Checks

`oblique check projects.cookbook.beatless.patch --duration 48 --strict` passes. All hard checks of `oblique critique` pass.
