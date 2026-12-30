# Stage checklist (Gate 4)

Gate 4 is a 60-minute rehearsal on the Mac, with a sound card and a MIDI controller, that passes the
ten items below. It is run in one sitting by `tools/rehearsal.py`, which measures item 2 itself and
asks about the other nine. The results go to [docs/gates/gate4.md](gates/gate4.md).

**Not run yet** (2026-12-30). None of the ten items has passed on a Mac. Try 10 to 13 of
[mac-checks.md](mac-checks.md#still-to-do) and its trial of five minutes first.

The script is a checklist, not a fix: a failure is reported against the package that owns it (in the
results table) and is fixed there.

## Before the rehearsal (on the Mac)

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'                 # psutil, used by the script, is in [dev]
oblique list-devices                    # the sound card and the MIDI controller
oblique list-monitors                   # the index or name of the second display
```

Plug in the sound card, the MIDI controller and the second display. Close other heavy applications.
Set the second display to 1920x1080 in System Settings: in fullscreen the show is drawn at the display's
size, and at another size item 2 is recorded as `NOT RUN`. Have a patch that opens the sound card (Umbra with
`UMBRA_DEVICE`, or the microphone patch, both in [mac-checks.md](mac-checks.md#10-live-sound)) and a patch with scenes, such as `projects.demo.demo_scenes`
(or your own with the same keys). Umbra, `projects.umbra.patch`, has sliders and MIDI defaults for
the rest.

## Running it

In one terminal, start the show with the panel on the laptop and the picture on the second display:

```bash
oblique live projects.umbra.patch --width 1920 --height 1080 --fullscreen --monitor "<part of name>" --midi all
```

In a second terminal, find the show and start the rehearsal (60 minutes by default):

```bash
oblique ctl --list                          # the process id of the show
python tools/rehearsal.py --session <PID> --minutes 60
```

The script prints items 1 and 3 to 10 when it starts, and asks about them at the end. Some of them would spoil
item 2, which allows no dropped frame and needs the same show to answer for the whole hour, so go in this order:

1. **Before the hour, in shows of their own:** item 3 (another patch), item 4 (it restarts the show), item 6 (another
   patch), item 7 (an edit of the patch may hold up a few frames) and the unplugging in items 1 and 9.
2. **During the hour, on the running show:** items 5, 8 and 10.

Answer for what you saw in both parts. It samples `stats.get` every 10 seconds into
`.oblique/rehearsal/<time>/samples.csv` and writes `docs/gates/gate4.md`.

Exit status: 0 when all ten items pass, 1 when one fails, 2 when none fails but one is not run.
Without a terminal on standard input the script asks nothing, and every manual item is recorded as
`NOT RUN`. A `NOT RUN` is never a pass.

## The ten items

Each item says who checks it: **script** (measured by `tools/rehearsal.py`) or **you** (answered at
the terminal, with the script's evidence in the results file).

### 1. Fullscreen on the second display, panel on the laptop

**Checked by:** you.

Start with `--fullscreen --monitor <index or part of name>` (see `oblique list-monitors`).

- The picture fills the second display, and the panel is on the laptop.
- Click in the terminal: the output window does not minimise (its `AUTO_ICONIFY` hint is off).
- Unplug the display, then `oblique ctl subscribe events=status` prints a `display` entry with
  `lost`, and the picture carries on in a window on the primary display. Plug it back in and leave it.

Pass when all three hold. The script records the `display` status changes it saw.

### 2. 60 minutes at 1080p with 0 dropped frames and memory growth under 5%

**Checked by:** script.

The run is 60 minutes with the show at 1920x1080. Over the run, `tools/rehearsal.py` checks:

- `dropped` from `stats.get` (telemetry) did not rise between the first and the last sample.
- Resident memory of the show's process (psutil) did not grow 5% or more from the baseline: minute
  5 of a run of ten minutes or more, else the 30-second sample. The rule is the one of `tools/soak.py`.
- The show answered every sample.

The result is NOT RUN for a run under 60 minutes or at another size, with the measured figures in the
evidence. It is FAIL when any of the three rules is broken.

Check it by hand with `oblique ctl stats.get` (telemetry: `dropped`, `memory_peak_mb`, which only
rises, so use the process's own resident memory for growth).

### 3. Sound-card input drives the picture, and the offset is calibrated

**Checked by:** you.

- Run a patch that opens the sound card, such as the microphone patch: claps and music move the
  picture.
- `oblique ctl stats.get` shows `audio.state` `ok`, `audio.live` `true` and `audio.source` naming the
  device.
- The offset is calibrated: run `oblique calibrate` with the sound output you use, which stores the
  offset in `~/.config/oblique/config.toml` under `[av_offset_ms]`. Then `audio.av_offset_ms` in
  `stats.get` shows that value. A flash on the picture and the click from the calibration line up.

Pass when the picture reacts to the sound with no visible delay, and the offset is the stored one.

### 4. Eight MIDI knobs learned, and still mapped after a restart

**Checked by:** you. The script reads the learned mappings at the end.

- With the controller plugged in, `oblique ctl midi.list` shows `devices` with its name.
- For each of the eight knobs: `oblique ctl midi.learn key=<key>` (for example `grade.exposure`), or
  press `M` in the panel on the focused slider, then move the knob within 10 seconds. The status
  `midi` entry shows `learned` with the mapping.
- `oblique ctl midi.list` shows eight mappings with `source` `file`. They are kept in `midi.json`
  beside the patch.
- Stop the show (`oblique ctl quit`), start it again, and check: `midi.list` still shows the eight, and
  each knob moves its value.

Pass when all eight work after the restart. The script's evidence line counts the `file` mappings at
the end of the run.

### 5. Four presets recalled, two with a morph

**Checked by:** you. The script counts the presets of the patch at the end.

```bash
oblique ctl preset.save name=intro
oblique ctl preset.save name=verse slot=2
oblique ctl preset.save name=chorus slot=3
oblique ctl preset.save name=outro
oblique ctl preset.load name=intro                  # instant
oblique ctl preset.load name=chorus morph_s=2       # a morph of two seconds
oblique ctl preset.load name=verse morph_s=4        # a morph of four seconds
oblique ctl preset.list                             # the four, with their slots
```

In the panel, `s` saves a preset under the name it asks for, and Shift with 1 to 9 loads the slot.

Pass when each of the four recalls its values, and the two morphs run over their time and not at once.

### 6. Three scenes reached by key and by MIDI note, with fades

**Checked by:** you. The script counts the scenes at the end. Use a patch with three scenes, such as
`projects.demo.demo_scenes` (scenes `rings`, `drift`, `lattice`).

- `oblique ctl scene.list` shows three scenes, with one `current`.
- By key: in the panel, keys `1`, `2` and `3` fade to each scene in turn.
- By MIDI note: `oblique ctl midi.learn action=scene.go args='{"name": "drift"}'`, then press the note.
  Learn the note with the key or the action, as item 4.
- Each change fades (the picture crosses over, not a cut) and `oblique ctl subscribe events=status`
  shows `scene` changing with `fading_from` set during the fade.

Pass when all three scenes are reached both ways, with a fade.

### 7. Ten live code edits, two of them deliberate errors, with no glitch on the output

**Checked by:** you. The script counts the error events and reloads during the run.

Run `oblique live` on a patch you may edit. Make ten saved edits to the patch or its shader, two of
them deliberate errors (a syntax error, and an exception in `tick`).

- `oblique ctl subscribe events=status,error` shows a `reload` entry with `state` `ok` after each good
  edit, and `failed` plus an `error` event after each broken one, with its file and line.
- The output keeps its last good picture through a broken edit: no black or white flash. Fix the edit
  and the picture follows again, with no restart.

Pass when all ten edits end as the patch should, and the two errors show in the panel and do not blank
the output.

### 8. Blackout, freeze and panic from the output window

**Checked by:** you.

In the output window (the one on the second display, with focus on it):

- `b` toggles blackout: the picture fades to black and back.
- `f` toggles freeze: the picture stands still while the sound and the patch go on.
- `ctrl+p` panic: black at once, the trails cleared, a freeze ended, and the initial scene returned.

The same is available as `oblique ctl blackout`, `oblique ctl freeze` and `oblique ctl panic`. After
panic the output stays black until `oblique ctl blackout on=false`.

Pass when all three keys work from the output window, and the `blackout` and `frozen` status entries
change with them.

### 9. Audio interface and MIDI controller unplugged and replugged

**Checked by:** you. The script records the `audio` and `midi` status changes it saw.

Run with `oblique ctl subscribe events=status` in a third terminal.

- Unplug the sound card: within a second the `audio` entry says `lost`. The picture carries on
  (analysis hears silence). Replug it: within a few seconds `audio` says `ok`, and the picture reacts
  again.
- Unplug the MIDI controller: `midi` says `lost` and names the device. Replug it: `midi` says `ok`, and
  the learned knobs work again.

Pass when both come back with no restart, and the show does not exit.

### 10. The display stays awake

**Checked by:** you.

On the Mac, while the show runs (the show starts `caffeinate -d -w <pid>`):

```bash
pgrep -fl "caffeinate -d -w"            # one line, with the pid of the show
```

Leave the show running with the output on the second display and no input for 15 minutes. The display
stays on; it does not sleep or go to the screensaver.

Pass when the caffeinate line is there and the display stays on for 15 minutes.

## What the script records

`tools/rehearsal.py` writes:

- `samples.csv`: one row per `stats.get`, every 10 seconds, with the telemetry, the audio state and the
  resident memory of the show's process.
- `docs/gates/gate4.md`: the ten items with their result (PASS, FAIL or NOT RUN), the owner of each item
  for a failure, and the evidence. PASS means measured by the script, or a person typed `y` at the
  terminal. NOT RUN means it was not measured or not answered. Nothing is recorded as passed that was
  not checked.
