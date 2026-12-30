# Playing with an Elektron machine

A running show follows the clock and the patterns of a Tonverk, or of any other sequencer that sends MIDI
clock and program changes. The picture then knows the beat and the bar, and a pattern can bring up a scene.

The menu names below are from the Tonverk manual (OS 1.5.2). Nothing here has been tried on a Tonverk
yet; the check is in [mac-checks.md](mac-checks.md#elektron-machine-clock-and-patterns).

## On the machine

1. Connect it by USB, with `SETTINGS > USB CONFIG` on `USB AUDIO/MIDI`. For Overbridge, connect `MIDI OUT` to a
   USB MIDI interface as well: choosing `OVERBRIDGE` turns `USB AUDIO/MIDI` off, and probably MIDI over USB with it.
2. In `SETTINGS > MIDI CONFIG > SYNC`, turn on `CLOCK SEND` and `TRANSPORT SEND`, and set `PROG CH SEND` to `ON TIME`.
   With `AHEAD` the picture changes before the pattern does.
3. In `PORT CONFIG`, `OUTPUT TO` must include the port that you use.

`oblique list-devices` shows its MIDI input. `oblique live <patch>` opens every input; `--midi tonverk` opens
only the ones with that in their name.

## In a patch

```python
from oblique import BeatClock, ObliquePatch, Scene

beat = BeatClock(bpm=126)  # the tempo for renders, and for shows without a clock
rotation = lambda: 360 * beat.bar_phase
intensity = beat.pulse()   # 1 on each beat, then fades
turn = beat.over(16)       # 0 to 1 over 16 beats

ObliquePatch(scenes={
    "verse": Scene(verse, pattern="A01"),
    "drop": Scene(drop, pattern=["A02", "A03"], fade_s=0),
})
```

`beat`, `phase`, `bar`, `bar_phase` and `bpm` are numbers; `playing` and `synced` say whether the machine runs and
its clock comes in. `projects/demo/demo_clock.py` shows it at work.

- **Bar one** is where the machine was last started. If the show opens while it plays, the beat is right but the
  bar is not known: it counts from the first tick it hears. Press stop and play to set it.
- **Stop** holds the beat. If the cable goes, the beat goes on at the last tempo.
- **Patterns** `A01` to `H16` are the program changes 0 to 127, on any channel. While a clock is followed, only
  the machine that sends it changes scenes. A MIDI machine's `PROG` parameter sends program changes too, which
  look the same: leave it off, or give it numbers that no scene has.
- **Anything else** that a pattern should do is learned: `oblique ctl midi.learn action=preset.load
  args='{"name": "warm"}'`, then change to the pattern. Such a mapping comes before the scenes.
- **Too early or too late?** The offset of `oblique calibrate` moves the beat as it moves the sound.

The light path page and the [`gear`](control-protocol.md#status) entry of the status show the tempo and the pattern.
