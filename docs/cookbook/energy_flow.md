# Energy flow

**Brief:** Fine fire filaments that flow faster as the music gets louder.

A thin source feeds `FlowFieldModule`; the flow does the drawing.

![Contact sheet of energy_flow over `test:groove`](energy_flow.jpg)

Code: [`projects/cookbook/energy_flow/patch.py`](../../projects/cookbook/energy_flow/patch.py)

```bash
oblique sheet projects.cookbook.energy_flow.patch
oblique live projects.cookbook.energy_flow.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `energy` | speed of the flow (squared, so quiet parts are very slow) | Slow evolution that follows loudness. |
| `kick` | brightness and width of the source, and one crisp ring on top that widens and is gone | Trails smear hits, so the sharp event bypasses them. |
| `groove` | a ring with drums, three horizontal threads without | The break is another form. |

`FlowFieldModule` starts black and fills in the first second or two.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Cold water

Replace

```python
palette="ember"
```

with

```python
palette="ice"
```

### Long smoke: slower fade, larger swirls

Replace

```python
decay=1.1,
```

with

```python
decay=0.4,
```

Replace

```python
curl_scale=lambda: 1.3 if f.groove > 0.5 else 0.7,
```

with

```python
curl_scale=0.5,
```

## Checks

`oblique check projects.cookbook.energy_flow.patch --duration 48 --strict` passes. All hard checks of `oblique critique` pass.
