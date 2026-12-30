# Triptych

Three pieces set to one 72-second dub techno track, each in a look of its own.

| Piece | What you see | After |
| --- | --- | --- |
| `halo` | A ring of light over black water, with someone standing before it | Umbra |
| `morphogen` | A pattern that divides and folds on a sphere by one chemical rule | Max Cooper |
| `sounding` | A dark vaulted hall that only waves of sound can show | Work featured in Rendah Mag |

| Time | Music | Halo | Morphogen | Sounding |
| --- | --- | --- | --- | --- |
| 0:00 | Chords, no kick | The ring rises, cold | One cell divides | Chords bring back points of stone |
| 0:16 | First drop | It catches fire, then sinks half way | The colony covers the body | Kicks light the vaults, every fourth one red |
| 0:36 | Breakdown | It turns edge on, to a line | Close by, the cells join into folds | A great room with a red body in it |
| 0:48 | Second drop | Three rings turn, then line up | Kicks tear holes, which grow in again | The hall twists, the body flies ahead |
| 1:08 | Echoes | It sinks | The pattern starves | Dark |

## Run them

```bash
oblique live projects.triptych.halo.patch --width 1920 --height 1080
TRIPTYCH_TRACK=/path/to/track.wav oblique live projects.triptych.sounding.patch
TRIPTYCH_DEVICE=Digitakt oblique live projects.triptych.morphogen.patch
oblique render projects.triptych.sounding.patch --duration 73.5 --fps 60 \
    --width 1920 --height 1080 --set hall.samples=3 --output sounding.mp4
```

Scenes follow the kicks, not the clock, so other music works too: a run of kicks is a drop, and
0.75 seconds without one is a break. Everything after the second run plays the look of the second drop.

## Play them

`grade.exposure` is the master brightness of each. The rest of the values worth riding:

| Key | What it does |
| --- | --- |
| `halo.light`, `halo.flare`, `halo.swell`, `halo.mist`, `halo.turn` | Light of the rings, length of the filaments, height of the waves, mist, speed of the turns |
| `body.growth`, `body.relief`, `body.waves`, `body.key` | Speed of the growth, how far it stands out, light of the kick waves, light from the side |
| `hall.light`, `hall.pace`, `hall.sound`, `hall.tear`, `hall.red` | Light of the waves, speed of the walk, speed of the sound, tearing on hats, the red waves |
| `body.samples`, `hall.samples` | Looks per pixel: 1 for live, 3 for a video |

## How it is built

- `track.py` synthesises the track on first use and caches it beside the test audio.
- `oblique.Score` turns `AudioFeatures` into what a staged piece needs: drops, breaks, the age of each hit.
- Each piece is one module, private to its folder, that ends in `.finish()`.
- Morphogen keeps its pattern from frame to frame, so it has to be rendered from the start.
