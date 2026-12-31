# Umbra

An audio-reactive performance patch. Luminous dye is drawn through a flow field
by the music, in three scenes that melt into each other.

| Scene | When it plays by itself | Look |
| --- | --- | --- |
| Strata | No kick: intros, breakdowns | Cold woven threads, one per frequency band |
| Corona | Alternate drops | An eclipse whose edge is the spectrum, then a horizon |
| Lattice | Alternate drops | A grid of sparks pulled into one vortex, then two |

## Run it

```bash
oblique live projects.umbra.patch --width 1920 --height 1080
UMBRA_TRACK=/path/to/track.wav oblique live projects.umbra.patch
UMBRA_DEVICE=Digitakt oblique live projects.umbra.patch
oblique render projects.umbra.patch --duration 47 --width 1920 --height 1080 --fps 60 --output umbra.mp4
```

Without a track or device it plays the 47-second `groove` test track, which
`oblique/inputs/audio/testsignals.py` synthesises on first use and caches.

## Play it

Everything runs by itself. The values below take over when you set them, with `oblique ctl params.set` or a knob.

| Value | MIDI CC | What it does |
| --- | --- | --- |
| `umbra.scene` | 20 | 0 corona, 1 strata, 2 lattice, fractions blend. Below 0 follows the music |
| `umbra.intensity` | 21 | How much light the music puts in |
| `umbra.flow` | 22 | Speed of the flow field |
| `umbra.trail` | 23 | How long light hangs in the air |
| `umbra.palette` | 24 | 0 ember, 1 ultraviolet, 2 bone. Below 0 follows the scene |
| `grade.exposure` | 25 | Master brightness. 0 is blackout |
| `umbra.shot` | none | 0 wide, 1 close. Below 0 alternates every 16 kicks |
| `grade.bloom`, `grade.fringe`, `grade.grain` | none | Finish |
