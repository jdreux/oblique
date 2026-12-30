# Tunnel

**Brief:** A corridor of turning frames, seen from off centre.

Feedback with zoom: `EchoModule` shows the last eight states of one small frame, each larger than the one before.

![Contact sheet of tunnel over `test:groove`](tunnel.jpg)

Code: [`projects/cookbook/tunnel/patch.py`](../../projects/cookbook/tunnel/patch.py)

```bash
oblique sheet projects.cookbook.tunnel.patch
oblique live projects.cookbook.tunnel.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `kick` | size of the newest frame, its width and the exposure | The swell travels down the corridor over the next second: an echo of the hit. |
| `groove` | squares with drums, rings without | Another form in the break. |
| time | the source turns | The corridor twists. |

`EchoModule` keeps 64 frames. At `sim_scale=1.0` that is over 1 GB at 1080p and `check` fails with `TEXTURE_MEMORY`.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Triangles, turning faster

Replace

```python
sides=4,
```

with

```python
sides=3,
```

Replace

```python
rotate=lambda: 9.0 if
```

with

```python
rotate=lambda: 15.0 if
```

### Straight down the middle, warm

Replace

```python
colour.to(TransformModule, scale=(0.82, 0.82), pivot=(0.95, 0.75))
```

with

```python
colour
```

Replace

```python
palette="ultraviolet"
```

with

```python
palette="ember"
```

## Checks

`oblique check projects.cookbook.tunnel.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.02 (at least 0.25). The steady turn of bright edges is most of the motion, and a kick's swell is spread over a second.
