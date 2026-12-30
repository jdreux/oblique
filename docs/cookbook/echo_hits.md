# Echo on hats

**Brief:** Every hat throws a pair of lines, and what is left of them draws a star.

Two parallel lines jump to a new angle on each hat; `EchoModule` keeps the earlier ones.

![Contact sheet of echo_hits over `test:groove`](echo_hits.jpg)

Code: [`projects/cookbook/echo_hits/patch.py`](../../projects/cookbook/echo_hits/patch.py)

```bash
oblique sheet projects.cookbook.echo_hits.patch
oblique live projects.cookbook.echo_hits.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `hat_count` | the angle of the lines | One new position per hit, the same at any frame rate. |
| `hat` | width and brightness of the new pair | The newest hit leads the eye. |
| `groove` | close, still copies with drums; shrinking, turning ones without | Another shape in the break. |
| `kick` | the small rings at the still point | Keeps the pulse visible. |

`test:groove` has no hats from 22.9 s to 26.7 s, so the picture empties there by itself.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Triangles instead of parallel lines

Replace

```python
shape="line",
count=2,
spread=0.42,
radius=0.5,
```

with

```python
shape="polygon",
sides=3,
count=1,
radius=0.45,
```

### Cold, with a longer memory

Replace

```python
["#3d0700", "#ff4a12", "#fff0dc"]
```

with

```python
["#04163d", "#2b86ff", "#eaf6ff"]
```

Replace

```python
decay=0.84,
```

with

```python
decay=0.95,
```

## Checks

`oblique check projects.cookbook.echo_hits.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.13 (at least 0.25). It reacts to hats; the measure follows rises of loudness, which are mostly kicks.
