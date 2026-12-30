# Playable

**Brief:** A lattice of points under six MIDI knobs, with four presets.

Put the values worth riding on knobs, and save pictures you like as presets.

![Contact sheet of playable over `test:groove`](playable.jpg)

Code: [`projects/cookbook/playable/patch.py`](../../projects/cookbook/playable/patch.py)

```bash
oblique sheet projects.cookbook.playable.patch
oblique live projects.cookbook.playable.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| `kick` | size and brightness of the points | The hit is on every point, but each is tiny. |
| `groove` | points with drums; a mesh twisted into rings without | The break is another form. |
| MIDI CC 20 to 25 | `dots.count`, `dots.spread`, `warp.amount`, `warp.scale`, `fold.segments`, `colour.shift` | Six knobs, each changing the picture in a different way. |

`controls(...)` marks the values worth playing, which `oblique ctl params.list` gives as `shown`. `midi_map(cc, key)` binds a knob by default; `oblique ctl midi.learn key=dots.count` learns another. Without MIDI hardware the presets and `oblique ctl params.set` do the same job.

## Presets

```bash
oblique live projects.cookbook.playable.patch --preset flower
oblique render projects.cookbook.playable.patch --t 12 --preset swarm
oblique ctl preset.load name=core morph_s=4    # in a running show, over 4 seconds
```

`oblique ctl preset.save name=<name>` saves a new preset. The files are in `projects/cookbook/playable/presets/`.

| Slot | Preset | Picture |
| --- | --- | --- |
| 1 | `lattice` | A plain square lattice, mirrored |
| 2 | `flower` | Concentric amber circles of points |
| 3 | `swarm` | A dense, strongly warped swarm in cold light |
| 4 | `core` | A few small red rings in black |

## Two variations

Each is an edit to `patch.py`, tried as written.

### Start as the flower

Replace

```python
name="fold", segments=5,
```

with

```python
name="fold", segments=8,
```

Replace

```python
name="warp", mode="noise", amount=0.05
```

with

```python
name="warp", mode="noise", amount=0.12
```

### Nested polygons in the break

Replace

```python
else "grid",
```

with

```python
else "polygon",
```

## Checks

`oblique check projects.cookbook.playable.patch --duration 48 --strict` passes.

One hard check of `oblique critique` fails, on purpose: `AUDIO_LINK` measures 0.16 (at least 0.25). The lattice turns and warps continuously, which outweighs the size of the dots on a kick.
