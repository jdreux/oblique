# Kaleido media

**Brief:** A still picture folded into a slowly turning rosette.

One picture, `SymmetryModule`, and movement of the picture underneath the mirrors.

![Contact sheet of kaleido_media over `test:groove`](kaleido_media.jpg)

Code: [`projects/cookbook/kaleido_media/patch.py`](../../projects/cookbook/kaleido_media/patch.py)

```bash
oblique sheet projects.cookbook.kaleido_media.patch
oblique live projects.cookbook.kaleido_media.patch
```

## What drives what

| Signal | Drives | Why |
| --- | --- | --- |
| time | which part of the picture is under the mirrors, and its turn | A still becomes endless material. |
| `kick` | one ripple of distortion and a lift in exposure | A small, sharp event over the whole rosette. |
| `groove` | 12 wedges with drums, 4 without | Fine and dense against open. |

Replace `still.png` with your own picture. Thin light shapes on black work best; a photo with a bright background does not.

## Two variations

Each is an edit to `patch.py`, tried as written.

### Six folds instead of twelve

Replace

```python
segments=lambda: 12 if f.groove > 0.5 else 4
```

with

```python
segments=lambda: 6 if f.groove > 0.5 else 2
```

### Gold on black

Replace

```python
["#04202a", "#1f9c94", "#f2e9d0"]
```

with

```python
["#2a1400", "#c98a1e", "#fff4d0"]
```

## Checks

`oblique check projects.cookbook.kaleido_media.patch --duration 48 --strict` passes. All hard checks of `oblique critique` pass.
