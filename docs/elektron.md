# Playing with an Elektron machine

A patch can hear every track of an Elektron machine by its name, and follow its clock and patterns. For a patch
that is ready to change, plug the machine in and run:

```bash
oblique new patch my_patch --template elektron
oblique live projects.my_patch.patch
```

## On any patch, from the map

Play a patch with `oblique path <patch>`, in Oblique.app, or with `oblique live <patch> --path`, and plug the machine in.
Within a second or two the page says "Syntakt is plugged in." **Use its sound** puts it in the place of the patch's own sound,
whatever that was, without touching the patch's files. The patch is not stopped. The panel then shows every channel by name,
each with its loudness now. **Back to the patch's own sound** undoes it, and so does the end of the show. A machine that was
turned down stays under **Inputs**.

- A patch that was not written for a machine hears the **main mix**, as it would a track. One with `elektron()` has the tracks by
  name, also if it names another machine: the names are found where the machine that is plugged in has them.
- You hear the machine from its own outputs. Oblique does not play it a second time, here or with `elektron()`.
- Pulled out, it is silent, and heard again when it is back.
- From a shell: `oblique ctl machine.use name=tonverk`, and `name=null` to go back. `oblique path <patch> --audio device:tonverk`
  starts with it.
- On a Mac, a machine is noticed without any break in the sound that plays. Taking it can restart the sound system once.

## Tracks by name

Set `USB CONFIG` to `OVERBRIDGE` on the machine, and install Elektron's Overbridge, which brings the sound driver.

```python
from oblique import AudioFeatures, ObliquePatch, elektron

box = elektron("tonverk", names={"kick": "track 1", "pads": "bus 2"})

radius = lambda: 0.2 + 0.2 * box["kick"].hit      # 1 at each hit, then fades
brightness = box["pads"].bind("level")            # loudness from 0 to 1
section = AudioFeatures(box)                      # the main mix, as of any other sound

ObliquePatch(audio_output=box, tick_callback=...)
```

`elektron()` without a name takes whichever machine is plugged in, so one patch works with any of them. The names
are the same on all: `main`, `track 1` and up, `external in`, and where the machine has them `bus 1`, `send fx 1`,
`fx track`, `delay`, `reverb`, `chorus`. The Analog Rytm's drum tracks are `bd`, `sd`, `rs/cp` and so on, or by number.
Elektron's own names work too (`AUDIO TRACK 1 L-R`). `oblique list-machines` lists them all, and `oblique list-devices`
marks a machine that is plugged in.

Each channel has `level`, `hit`, `hits` (seconds since each of the last eight, newest first), `age` (since the last)
and `count`. A hit is any sharp rise of the loudness, so it works for any sound that is on a track of its own. A
channel is also an audio input, for `AudioFeatures(box["track 1"])` and every other operator.

- **Not plugged in?** The show runs, the channels are silent, and it is heard within about a second of being plugged in.
- **Only the mix is heard?** The log says how many channels arrive. Set `USB CONFIG` to `OVERBRIDGE`. The
  Analog Four MKI, Analog Keys and Analog Rytm MKI send at most eight channels, chosen in Overbridge's control panel; how
  they are then numbered is not known, so check the names against what you hear.
- **A name that this machine lacks**, such as `bus 1` on a Digitakt, stays silent and is logged once. One that
  no machine has is an error.
- **Without the machine**, `--audio test:groove` stands in: every channel is then the whole sound. A recording with all
  the machine's channels, in the order of the manual, is split as the machine is. A render without
  `--audio` is silent.
- **A clock at the same time:** Overbridge may turn MIDI over USB off; see the next section.

The channels come from appendix D of
[Elektron's Overbridge manual](https://www.elektron.se/media/2026/08/Overbridge-User-Manual_260826.pdf)
(August 2026): Tonverk, Digitakt and Digitakt II, Digitone, Digitone Keys and Digitone II, Syntakt, Analog Rytm, Analog
Four, Analog Keys and Analog Heat. **None has been tried on a real machine yet.** The check is
[number 16](mac-checks.md#16-elektron-machine-tracks-by-name).

## Clock and patterns

A running show follows the clock and the patterns of a Tonverk, or of any other sequencer that sends MIDI
clock and program changes. The picture then knows the beat and the bar, and a pattern can bring up a scene.

The menu names below are from the Tonverk manual (OS 1.5.2). Nothing here has been tried on a Tonverk
yet; the check is in [mac-checks.md](mac-checks.md#elektron-machine-clock-and-patterns).

### On the machine

1. Connect it by USB, with `SETTINGS > USB CONFIG` on `USB AUDIO/MIDI`. For Overbridge, connect `MIDI OUT` to a
   USB MIDI interface as well: choosing `OVERBRIDGE` turns `USB AUDIO/MIDI` off, and probably MIDI over USB with it.
2. In `SETTINGS > MIDI CONFIG > SYNC`, turn on `CLOCK SEND` and `TRANSPORT SEND`, and set `PROG CH SEND` to `ON TIME`.
   With `AHEAD` the picture changes before the pattern does.
3. In `PORT CONFIG`, `OUTPUT TO` must include the port that you use.

`oblique list-devices` shows its MIDI input. `oblique live <patch>` opens every input; `--midi tonverk` opens
only the ones with that in their name.

### In a patch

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
