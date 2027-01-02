# Live tests

What must still be tried on a real Mac, with a person watching or with real gear. Everything else is
tested without one. The order below is the one to follow; each block of tests is one sitting.

State on 2026-12-30, on an M1 Pro (macOS 26.5.2, 120 Hz display). When a test is done, tick it here with
the date and what you saw, and move it to [Done on the Mac](#done-on-the-mac) if nothing is left of it.
New Mac checks go here too (see [AGENTS.md](../AGENTS.md)).

## Still to do

Without gear, about an hour:

- [ ] 1. [Judder and frame rate](#1-judder-and-frame-rate), first the five minutes of [which cause](#which-cause)
- [ ] 2. [Dark gradients and sharpness](#2-dark-gradients-and-sharpness)
- [ ] 3. [Sound sync](#3-sound-sync)
- [ ] 4. [The studies in a window](#4-the-studies-in-a-window)
- [ ] 5. [Values, stage keys and scenes](#5-values-stage-keys-and-scenes)
- [ ] 6. [Editing while it plays](#6-editing-while-it-plays)

With Claude Code on the Mac:

- [ ] 7. [Building a patch together](#7-building-a-patch-together), with the gap in the sound when a loop turns
- [ ] 8. [Shows that an agent starts](#8-shows-that-an-agent-starts)
- [ ] 9. [Light path](#9-light-path). Swap and drop ([PR 102](https://github.com/jdreux/oblique/pull/102)), and presets, MIDI learn and blackout
  ([PR 103](https://github.com/jdreux/oblique/pull/103)), have never run on a Mac: step 3 and step 8, once in Oblique.app

With an audio interface, a MIDI controller and a second display:

- [ ] 10. [Live sound](#10-live-sound)
- [ ] 11. [MIDI controller](#11-midi-controller)
- [ ] 12. [Second display](#12-second-display)
- [ ] 13. [Pulling cables](#13-pulling-cables)
- [ ] 14. [Gate 4: the 60-minute rehearsal](#14-gate-4-the-60-minute-rehearsal)

With Elektron machines:

- [ ] 15. [Tonverk: clock, patterns, MIDI and Overbridge](#elektron-machine-clock-and-patterns)
- [ ] 16. [Any machine: its tracks by name](#16-elektron-machine-tracks-by-name)
- [ ] 17. [Taking a machine from the map](#17-taking-a-machine-from-the-map). Needs no patch of its own: the quickest look at 16 too
- [ ] 18. [Edge, the main demo, on a machine](#18-edge-on-a-machine)

If time is short, do 1, 3, 7, 14 and 15: they can change what gets built or stop a show.

## Before you start

```bash
cd ~/Documents/dev/oblique-rework          # or your checkout of the rework branch
git switch rework && git pull
source .venv/bin/activate
pip install -e '.[dev]'
```

Plug the Mac in and close heavy applications. Sound on. Closing the window, or `oblique ctl quit`
from a second terminal, ends a show.

## 1. Judder and frame rate

```bash
oblique live tests/reference_patches/ref_pan.py --width 1920 --height 1080
oblique live projects.demo.demo_audio_file --width 1920 --height 1080
```

Watch each for a minute.

Expected: the stripes glide sideways without judder or tearing. The rings of the second move with the track.
Each ends with a line `Frame pacing: N intervals, p50 … ms, p99 … ms, N dropped`: p50 near 16.7 ms and hardly any
dropped. The numbers are [in](#done-on-the-mac), about 60 fps for both on 2026-12-31. Left: watching them.

If a 60 Hz display or projector is at hand, repeat the first there: only the 120 Hz screen has been tried.

### Which cause

Five minutes, once, with the Mac plugged in, unlocked and its screen on. Leave the window in front and the machine alone; music plays, and
for 45 seconds a black window covers the picture.

```bash
caffeinate -dims python tools/pacing.py
```

It goes through seven parts by itself and prints a table with a row for each: normal, covered, map, reloads, no vsync,
silent, normal again. How to read it against `normal`:

- `NOT VALID`: the window was hidden outside the part `covered`, or the screen was locked or off. The numbers do not
  count; run it again. The run of 2026-12-31 was one of those.
- `normal` FAILs the limit: the unevenness is there with nothing else going on. `held up by` says where: the swap (macOS or
  the display), sleeping too long (timers), drawing, or work before the frame.
- `covered` WORSE: hiding the window explains the dip of the Gate 3 soak, and the limiter does not make up for it on
  this display. No clear difference: the fix holds. "says nothing": macOS did not count it as covered; then cover it by hand.
- `map` WORSE: the light path page costs frames, by copying pictures or by its threads.
- `reloads`: one late frame for each is expected. `longest` is how long the picture stood still.
- `no vsync` better: waiting for the display causes it. `silent` better: the sound thread or the audio clock does.
- `normal again` WORSE than `normal`: the machine changed, for example by getting warm.

Keep `summary.json` and `frames.csv` from the folder that it prints last. Repeat it on a 60 Hz display if there is one.

## 2. Dark gradients and sharpness

```bash
oblique live projects.umbra.patch
oblique live projects.umbra.patch --pixel-density auto
oblique live projects.umbra.patch --width 1920 --height 1080 --render-scale 0.5
```

Expected: no steps (banding) in the dark gradients. The second is as sharp as the Retina screen allows, the
third is softer. Resizing a window keeps the proportions and fills the window.

## 3. Sound sync

Once on the built-in speakers and once on the audio interface that you play through. The offset is kept for
each output.

```bash
oblique calibrate
```

Expected: a black window, a click twice a second and a white flash on each; the title and terminal
show the offset. Press Right (or Up) if the flash comes after the click, Left (or Down) if it comes
before, until they coincide; the flash moves in 5 ms steps. Press Enter. The command prints
`Offset for '<device>': N ms, saved to ….config/oblique/config.toml.` Run it again: it starts at N.
Press Esc: it prints `not saved` and the file is unchanged. Note the offset of each output.

```bash
oblique live projects.demo.demo_audio_file
```

Expected: the log shows `Output latency: …ms` and `Audio/video offset: N ms`, and the rings move with
the kick as heard, also after the change of output device (each uses its own offset).

## 4. The studies in a window

The five of `projects.studies` hold about 60 fps in a window ([measured](#done-on-the-mac) on 2026-12-31). Left: looking at
them, and the four of `projects.precise`. Give each a minute:

```bash
oblique live projects.studies.monument --width 1920 --height 1080     # then signal, shore, skin, colony, strata, drape, loom, chart
oblique live projects.precise.ratio --width 1920 --height 1080        # then shift: in full screen, are the lines sharp?
```

Expected: each starts without an error and stays near 60 fps (`oblique ctl stats.get`). `colony` is the
heaviest, and did not start on a Mac before its shader was fixed. Look at them as [blocks](blocks.md) to build
with, and note what looks wrong or cheap.

## 5. Values, stage keys and scenes

### Values

```bash
oblique live projects.umbra.patch
```

For a few minutes, from a second terminal, set values with `oblique ctl params.set key=grade.exposure value=1.4` and with
`ramp_s=2`, and save the patch file a few times, once with a syntax error.

Expected: the picture follows at once and does not stutter. The log names the file and line of the error, and the next
good save is `Reloaded`. Ctrl-C, closing the window and `oblique ctl quit` each end the show.

### Stage keys

```bash
oblique live projects.demo.demo_audio_file
```

With the output window focused, press `b`, `b`, `f`, `f`, Escape, `ctrl+p`, then `b`. Then, from a
second terminal:

```bash
oblique ctl params.set key=master.level value=0.5
oblique ctl blackout
oblique ctl blackout
oblique ctl freeze
oblique ctl freeze
```

Expected: `b` fades to black without a hitch and `b` again fades back; `f` holds the picture while
the sound goes on and `f` again jumps to the present; Escape does nothing; `ctrl+p` cuts to black at
once, and `b` brings the patch back with its trails starting over. `master.level` 0.5 halves the
brightness, and the two blackouts return to that level. Repeat the keys on an AZERTY or other
layout if one is used on stage.

### Scenes

```bash
oblique live projects.demo.demo_scenes:auto_patch --width 1920 --height 1080
```

Let it run for 5 minutes; it fades to the next scene every 10 seconds. Close the window.

Expected: every fade is smooth, also the first into each scene, and the frame summary logged on exit
reports 0 dropped frames.

On 2026-12-31, 39 seconds of it ran at 60 fps with 9 of 2,349 intervals dropped, so not 0. Whether a fade causes them is
not known. Left: the 5 minutes, and watching the fades.

Then `oblique live projects.demo.demo_scenes`, and from a second terminal `oblique ctl scene.go name=drift`, `lattice` and
`rings`. Expected: it fades between the scenes, and `ctrl+p` in the window returns to the first one.

## 6. Editing while it plays

```bash
cp projects/umbra/patch.py /tmp/umbra-before.py
cp oblique/modules/effects/shaders/bloom-grade.frag /tmp/bloom-before.frag
oblique live projects.umbra.patch
```

Set two values with `oblique ctl params.set`, then make 20 edits, saving after each: about ten in
`projects/umbra/patch.py` (such as adding `trail=0.9` or `flow=2.0` to `UmbraParams(...)`) and ten in
`oblique/modules/effects/shaders/bloom-grade.frag` (such as a factor on the final colour). Make one of
the Python edits a syntax error and one of the shader edits a misspelt name, and fix each with the
next edit.

Expected: every edit shows within half a second. The music never stops, clicks or starts over. The
set values stay and the glowing trails go on through each reload; the flow under them may
jump, as Umbra starts its own clock afresh. Each of the two errors appears once in the log with
its file and line, while the picture goes on. Note the times in `Reloaded in N ms` and the `dropped`
count: a Python edit may hold up a few frames.

```bash
cp /tmp/umbra-before.py projects/umbra/patch.py
cp /tmp/bloom-before.frag oblique/modules/effects/shaders/bloom-grade.frag
```

## 7. Building a patch together

One real session, the way [building-together.md](building-together.md) describes it. It has never been used by
a person with sound. In one terminal, on a copy of a patch or one of your own:

```bash
mkdir -p projects/tryout && cp projects/studies/shore.py projects/tryout/shore.py
oblique live projects/tryout/shore.py --with-agent
```

In a second terminal, in the same folder:

```bash
claude mcp add oblique -- "$(which oblique)" mcp
claude                                         # "Let's work on the patch that is running."
```

1. Say what you want in your own words. Expected: the agent looks at the running show, asks for a direction if you
   gave none, and does not ask twice.
2. Ask for options. Expected: `oblique ctl options.show step=1` goes through them while the music plays, `options.keep` keeps one, and the agent carries on
   from your choice without being told.
3. Write a note about a moment: `oblique ctl note.add text="…"`. Expected: the agent answers to that moment.
4. Set a value with `oblique ctl params.set`. Expected: the agent sees the value and writes it into the file, and the picture does not jump.
5. Keep a take with `oblique ctl take.save`, change something, then `take.go step=-1` and `step=1`. Expected: both versions come back, files too.
6. `oblique ctl loop.set start=30 end=38` goes round that passage; `loop.clear` ends it. **Listen to the turn**: the sound output
   is opened again each time, so a short gap is expected. Note how long it is, whether it clicks, and whether you
   could work with it. Expected: the picture turns with the sound.

What matters most is whether it feels like directing. Note where you waited, and what you had to say twice.
`rm -r projects/tryout` afterwards, or keep it.

## 8. Shows that an agent starts

An MCP server that may start shows by itself, in Claude Code. Run `claude mcp remove oblique` if it is there from 7, then
`claude mcp add oblique -- "$(which oblique)" mcp --allow-live-control`. In a new session ask it to start
`projects.demo.demo_audio_file`, set a value, grab a frame and stop the show. Expected: a window opens and plays with
sound, the value changes on screen, the frame shows it, and the window closes. Start it again and quit the client:
the show goes on, and `oblique ctl quit` ends it. Then `claude mcp remove oblique` if it is no longer wanted.

## 9. Light path

The drawing of a patch as the pictures of its modules has only been made on Linux.

```bash
oblique light-path projects.studies.skin
oblique light-path projects.umbra.patch --audio test:groove --t 12 --module umbra
```

Expected: each prints the path of a picture. In it every module has its own still, none is black unless its module
draws nothing at that moment, and violet lines show what the sound moves. Compare `skin` with the running patch.

Then the page in the browser, live:

```bash
oblique path projects.umbra.patch
```

1. Expected: the browser opens within a few seconds, the sound plays, and every picture moves in time with it. Note
   the frames a second at the bottom right, at 640 x 360 and at 1920 x 1080 (**Resolution** in the settings, `⌘,`).
2. The same for `projects.studies.skin`, `projects.studies.shore` and the three of `projects.triptych`. Note the frames
   a second. The aim is 30 or more at one of the sizes.
3. Click a module, then use the arrow keys. Expected: the map glides to each, and its panel shows it large and moving.
   Escape shows the whole patch. Drag the map, and scroll and pinch on the trackpad. Expected: it follows the hand.
   Turn a dial. Expected: the picture changes at once, and a double click on the dial takes that back.
   Press `s`. Expected: what fits in the place of the module moves in the panel, and a click on one puts it there within
   half a second. Backspace takes the module out. `⌘Z` takes each back, also in Oblique.app.
   Drag the edge of the panel. Expected: it gets wider, the map makes room, and another patch opens as wide, also in
   Oblique.app after it was closed. Click the number of a dial, type one past its end and press Return. Expected: the picture
   follows, and the dial turns on from there.
   Press `y`, turn two dials, drop a module, and press `n`. Expected: everything is as it was at `y`, and the sound goes on.
4. Press `c`, then paste into a text editor. Expected: the file of the patch, `#` and the name of the step. The same with the
   **Copy path** button, in Safari and in Oblique.app.
5. Press `f`. Expected: the chosen step alone fills the screen, sharp. Escape goes back. Then choose 3840 x 2160 at
   **Resolution** in the settings and press `f` again. Expected: fine lines are sharper on a Retina screen. Note the frames a second at 2560 x 1440
   and 3840 x 2160. In Oblique.app, another patch and the next start keep the size.
6. Click in the track. Expected: picture and sound go there together.
7. Open the link in Safari and in Chrome. Expected: the same page in both.
8. With a controller connected, turn a knob. Expected: it appears under **Inputs** and its line moves.
   Choose **kick** there. Expected: the steps it drives get a violet outline.
   Press `m`, click a dial and turn a knob. Expected: the bar at the top names the knob, and the knob moves the dial once it
   passes its value. Do the same with the blackout and a pad. Press `p`, save a preset, turn a dial and load the preset over 2
   seconds. Expected: the dial glides back. Do this once in Oblique.app, where typing the name must not run any key.
9. In Oblique.app, the new bar: nothing sits above it, the three window buttons do not cover the house, and the window can be
   dragged by it. A double click on it makes the window large, and in full
   screen the house moves to the left edge. Press `t`. Expected: the menu of the sound opens under its button, and choosing in it works.
   Press `⌘P`, type `sho` and press Return. Expected: the list opens with a picture for each patch and the recent ones first, and
   Shore plays. `⌘P` and Return go back to the patch before. Press `⌘O` and choose a folder with a patch in it. Expected: it
   is in the list. Stop with Space, press `⌘P` and type a name with a space in it. Expected: the patch does not start before Return.
   `⌘,` opens the settings and closes them, and `⌘[` closes them too. Press Space. Expected: picture
   and sound stop, and the page stays. Turn a dial. Expected: the picture shows it. Space plays on from there, with the sound in time. Press
   `⇧⌘H` or the house. Expected: the light falls, the sound stops, and Space goes back to the patch, which plays on. Do this with a machine
   connected too. Choose a resolution in the settings of the home screen. Expected: the patch has it. In the settings choose a MIDI input. Expected: only that device appears under **Inputs**, also after the
   next start. The size chosen before this version is forgotten once.
10. Press Ctrl-C in the terminal. Expected: it ends within a second or two, and the page says that the show has ended.

Then beside a show, `oblique live projects.umbra.patch --width 1920 --height 1080`: run `oblique path` in a second
terminal. Expected: the page opens. Close it. Expected: the frame rate in `oblique ctl stats.get` is back where it was, and the picture never stopped.

## 10. Live sound

`UMBRA_DEVICE` and `TRIPTYCH_DEVICE` opened a named device on the Mac, but no sound has gone through it.

```bash
oblique list-devices
UMBRA_DEVICE="<part of the interface's name>" oblique live projects.umbra.patch
```

Expected: `oblique ctl stats.get` says `audio` `ok`, and the picture follows what you play into the interface with no visible delay. It
is played back to the default output, so turn that down or wear headphones.

Without an interface, use the microphone patch. A live input needs a patch that opens one. Wear headphones, as `oblique live` plays what it
captures. Replace `MacBook` with part of another input's name if need be.

```bash
cat > /tmp/mic_patch.py <<'EOF'
from oblique import AudioFeatures, ObliquePatch
from oblique.inputs.audio.core.audio_device_input import audio_device_like
from oblique.modules.audio_reactive.umbra import UmbraModule, UmbraParams
from oblique.modules.effects.bloom_grade import BloomGradeModule


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = audio_device_like("MacBook")
    umbra = UmbraModule(UmbraParams(width=width, height=height, audio=AudioFeatures(audio)))
    grade = umbra.to(BloomGradeModule)
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: grade)
EOF
oblique live /tmp/mic_patch.py
```

Expected: macOS asks once for microphone access, what the microphone hears comes out of the
headphones, claps and music move the picture with no visible delay, and the log shows no error.

## 11. MIDI controller

Tested with a fake MIDI port only. With a controller plugged in:

```bash
oblique list-devices
oblique live projects.umbra.patch --log-level INFO
# in another terminal
oblique ctl midi.list
oblique ctl params.list | head -40
oblique ctl midi.learn key=grade.exposure      # then turn a knob, within 10 s
# repeat for three more keys and knobs
oblique ctl midi.list
oblique ctl quit
oblique live projects.umbra.patch             # again
```

Expected: the start log and `midi.list` name the controller under `devices`. Each learn adds a mapping
with that device, its channel and CC number. Turning a learned knob does nothing until it passes the
current value, then moves it smoothly, without steps or jumps. After the restart the four knobs still
work, and `projects/umbra/midi.json` holds them. Delete that file afterwards if the mappings are not
wanted. `oblique live projects.umbra.patch --midi nosuch` warns, names the inputs, and runs.

`projects.demo.demo_midi` needs no gear, only the Mac's own MIDI bus. Turn on `IAC Driver` in Audio MIDI Setup and run
`oblique live projects.demo.demo_midi`. Expected: it opens; with the driver off it ends with an error that says to
turn it on.

## 12. Second display

Connect a projector or second display, leave the terminal on the laptop, and from the repository root:

```bash
oblique list-monitors
oblique live projects.demo.demo_audio_file --fullscreen --monitor <index or part of its name>
```

Expected:

1. The picture fills the external display, with no title bar, menu bar or dock, and the display does
   not change mode. The pointer is hidden while it is over the picture.
2. Clicking in the terminal does not minimise the output.
3. `pgrep -fl "caffeinate -d"` lists one process. Left alone for 15 minutes with the display set to
   sleep sooner than that, it stays on. After quitting, `pgrep` lists none.
4. Unplugging the display: the show goes on in a window on the laptop, with the pointer visible, and
   the log says `Monitor '<name>' was disconnected`. Sound does not stop.
5. `oblique live projects.demo.demo_audio_file --fullscreen --monitor nosuch` exits with
   `error[USAGE_ERROR]` and the names of the connected displays.

Also on the Retina screen, `--fullscreen --pixel-density auto` (no `--monitor`) is sharp and fills
the whole screen.

## 13. Pulling cables

Needs an audio interface and a MIDI controller. Save this as `/tmp/s8_patch.py`, replacing
`Scarlett` with part of your interface's name:

```python
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_device_input import audio_device_like
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.processing.fft_bands import FFTBands


def patch(width, height):
    audio = audio_device_like("Scarlett", chunk_size=256)
    params = SpectralVisualizerParams(width=width, height=height)
    spectrum = SpectralVisualizerModule(params, FFTBands(audio, num_bands=512))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: spectrum)
```

1. `oblique live /tmp/s8_patch.py`, play music into the interface and turn the output monitor down
   (the input is played back to the default output). Expected: the picture moves, and `oblique ctl stats.get` says `audio` `ok`.
2. With `oblique ctl subscribe events=status` in a second terminal, pull the interface's cable. Expected within
   1 s: the `audio` entry says `lost`, the picture keeps
   drawing and settles; no traceback, no frozen window.
3. Wait 30 s, plug it back in. Expected within 2 s (at most 10 s if a warning in the log shows that
   another stream was working): `audio` says `ok`, the picture follows the music again.
4. Unplug the MIDI controller. Expected within 2 s: the `midi` entry names it under `lost`. Plug it in: the name goes,
   and a mapped knob works again without learning.
5. Quit, unplug both, start again. Expected: the show starts with `audio` `lost`, then both come back
   when plugged in. With `--audio-required` instead it exits with an error naming the pattern.
6. `oblique live projects.demo.demo_audio_file` with the interface as the system's output. Pull it.
   Expected: sound moves to the built-in output within about 3 s and the picture never stops.
   Note whether it did: CoreAudio may move a stream by itself or keep writing to nothing.
7. **Quit with the lid shut.** Without an external display or another sound output, start
   `oblique path projects.studies.shore --no-browser` over ssh or from an agent, shut the lid, wait until the status says
   "sound lost" and 10 s more, then end it as `macos/play.py` does (close its stdin). Do this four times. Expected: exit
   code 0 each time, within about 6 s, and no new `Python-*.ips` in `~/Library/Logs/DiagnosticReports`. Before the fix it
   ended with -11 or -5, four times out of four. Once more, open the lid before quitting: the sound comes back or the
   picture goes on without it.

## 14. Gate 4: the 60-minute rehearsal

The last test before a show, and the one that replaces the most others. Follow
[stage-checklist.md](stage-checklist.md); do 10 to 13 first, so that the hour is not spent on finding faults.
A trial of five minutes shows whether frames are dropped:

```bash
oblique live projects.umbra.patch --width 1920 --height 1080 --fullscreen --monitor "<part of name>" --midi all
oblique ctl --list                                  # in a second terminal: the PID of the show
python tools/rehearsal.py --session <PID> --minutes 5 --results /tmp/trial.md   # answer s to the questions
```

Expected: `/tmp/trial.md` says `Dropped frames during the run: 0`. The gate allows none in an hour. Runs of one minute on
the Mac, before the frame timing was fixed, dropped 2 to 5, so this may fail: then note the count, and decide what a show
can live with before spending the hour.

## Elektron machine: clock and patterns

Number 15 in the list. With a Tonverk or another Elektron machine set up as [elektron.md](elektron.md) says, `BPM 126`, and patterns
A01 to A03 with something in them:

```bash
oblique list-devices                                 # its MIDI input is listed
oblique live projects.demo.demo_clock --midi tonverk # or part of the name that is listed
```

1. Press play. Expected: the `gear` entry of `oblique ctl subscribe events=status` shows the device, about `126.0 BPM` and, after a pattern
   change, the pattern. The rings and the lit step move with the metronome, and the first step falls on beat one.
2. Change to A02, then A03, then A01. Expected: `steps`, `rounds`, `orbit`, each at the pattern change.
3. Turn the tempo to 140. Expected: the picture is back on the beat within about a second.
4. Stop, then play. Expected: the picture holds, then starts again from bar one.
5. Pull the cable while it plays, and plug it in again. Expected: the picture goes on at the same tempo,
   the `gear` entry says `synced` false, and then it is on the beat again.
6. For the Tonverk: set `USB CONFIG` to `OVERBRIDGE` and note whether its MIDI input is still in `oblique list-devices`.
   If it is, take the second cable out of step 1 of elektron.md.
7. With the Tonverk already playing, start the show. Expected: the picture is on the beat within a second. Bar one may be
   wrong until you press stop and play on the Tonverk.
8. With `PROG CH SEND` on `ON TIME`, change pattern while it plays. Expected: the scene starts to change as the new pattern
   starts, not a bar early. Note any delay that you can see.
9. Let one pattern (A02) play for 10 minutes. Expected: the lit step in `steps` is still on the beat, and `gear`
   never says `synced` false.
10. Put a MIDI machine on a Bus or a Send FX track, with trigs on it, and its output on the USB port. Run
    `oblique ctl midi.learn action=blackout` and let a trig play. Expected: the note arrives and toggles the blackout, and
    the track's effects still sound. The manual says that both work together; nobody has tried it. `midi.list` shows the
    channel and note. `oblique ctl midi.unmap action=blackout` takes the mapping away.

Note for step 1: `tonverk` is a guess at the name of the MIDI input. Write down the name that `oblique list-devices` shows.

## 16. Elektron machine: tracks by name

With any Elektron machine, Overbridge installed and `USB CONFIG` on `OVERBRIDGE`, set up as
[elektron.md](elektron.md#tracks-by-name) says:

```bash
oblique list-devices                       # the machine is in the last column, with its number of inputs
oblique list-machines                      # it says "plugged in as", and lists its channels
oblique new patch machine_check --template elektron
oblique live projects.machine_check.patch
oblique ctl machine.list --json            # in a second terminal: the channels with their loudness now
```

1. Compare the number of inputs with the manual's: 36 for a Tonverk, 42 for a Digitakt II or Digitone II, 20 for a
   Syntakt, 12 for a Digitakt or Rytm MKII, 8 for a Digitone or Analog Four. Write down the device's name.
2. Play one track at a time. Expected: only that track and `main` have a `level` in `machine.list`. The rings of the first
   four tracks flash on their hits, the inmost for track 1. If a channel is off, note which.
3. Play a bus, a send effect and an external input. Expected: each shows up under its own name.
4. Pull the cable, wait, and plug it in again. Expected: the picture never stops, and the tracks are back by themselves.
5. While it plays, change `"kick"` to another name in the patch and save. Expected: no gap.

When all of it is right, set `tested=True` for the machine in `oblique/inputs/device/elektron/machines.py`.

## 17. Taking a machine from the map

First, without a machine: `python -m pytest tests/inputs/test_elektron.py -k core_audio`. It compares what Core Audio and
PortAudio say is plugged in, and has never run on a Mac. Then, with the machine set up as for 16 but not plugged in:

```bash
oblique path projects.studies.shore
```

1. While the track plays, plug the machine in. Expected: "... is plugged in." within about two seconds, and no gap in the sound.
   If nothing comes, compare its name in `oblique list-devices` with `pattern` in `oblique/inputs/device/elektron/machines.py`.
2. Press **Use its sound**. Expected: within about two seconds its tile under Inputs says "in use", the track has stopped, and the
   picture moves with the machine. The sound comes from the machine alone, without an echo from the Mac.
3. Play one track at a time. Expected: only the bars of that track and of `main` move.
4. Pull the cable and plug it in again. Expected: "unplugged", then "in use" by itself.
5. Press **Back to the patch's own sound**. Expected: the track plays from its start.
6. Set `USB CONFIG` to `USB AUDIO/MIDI` and do 1 and 2 again. Expected: "mix only", and what to change.

## Done on the Mac

On 2026-12-30, by an agent on the Mac unless it says otherwise. Do one again only when the code behind it changes.

| Check | Result | Again with |
| --- | --- | --- |
| Install and test suite, with golden frames, control socket, MCP server and `check` | 1,489 passed, none skipped, before the building blocks. With them all but one, which was fixed and passes ([PR 73](https://github.com/jdreux/oblique/pull/73)) | `python -m pytest` |
| Mac golden frames | Committed. `ref_audio`, `ref_chain`, `ref_feedback` and `ref_nested` redrawn on 2026-12-31 after the early modules went; they match the llvmpipe pictures. `module_NoiseBarsModule` redrawn the same day, for its new shader (`OBLIQUE_UPDATE_GOLDEN=1 python -m pytest tests/modules/test_audit_audio_reactive.py -k "golden and NoiseBars"`) | `python -m oblique.testing.golden --update`, look at them, commit |
| Halo, Morphogen, Sounding and Umbra in a window at 1080p | About 60 fps for a minute each, 2 to 5 frames dropped | `oblique live projects.triptych.halo.patch --width 1920 --height 1080` |
| Bench at 1080p | Every reference patch and Umbra under 10 ms at p99; taken before the fixes of [PR 72](https://github.com/jdreux/oblique/pull/72) | `oblique bench --suite --size 1920x1080 --output docs/bench/baseline-mac.json` |
| Studies at 1080p, off screen | 3.2 to 10.4 ms a frame | `oblique bench projects.studies.colony --size 1920x1080` |
| 100 reloads, and a patch that throws | Both pass | `tools/gate3.sh --mac` |
| Gate 3: the soak of Umbra | 25 minutes at 1800x1080, 58 fps, memory +2.2%. Accepted by Julien, who shortened the requirement from 60 to 20 minutes. One dip to 33 to 44 fps for 20 seconds, cause unknown, and one spike of render targets at the first reload ([gate3.md](gates/gate3.md)) | `caffeinate -dims tools/gate3.sh --mac` |
| `ref_pan` and `demo_audio_file` in a window at 1080p, 2026-12-31 | 60 seconds each at about 60 fps. `ref_pan`: 3,528 intervals, p50 16.65 ms, p99 18.95 ms, 7 dropped. `demo_audio_file`: 3,554 intervals, p50 16.67 ms, p99 20.88 ms, 6 dropped. By eye: number 1 | `oblique live projects.demo.demo_audio_file --width 1920 --height 1080` |
| The studies in a window at 1080p, 2026-12-31 | About 27 seconds each at about 60 fps, p99 17.8 to 19.5 ms. Dropped: Monument 2, Signal 2, Shore 4, Skin 4, Colony 5. By eye: number 4 | `oblique live projects.studies.colony --width 1920 --height 1080` |
| Values, blackout, freeze and `scene.go` by command, 2026-12-31 | Each command was accepted and the show stayed at about 60 fps. The picture was not looked at: number 5 | `oblique ctl scene.go name=drift` |
| Light path page, frames a second, 2026-12-31, in the web view of the app | The page before the map, at 640x360: 60 for Umbra, Skin, Shore, Halo, Morphogen and Sounding. At 1920x1080: 59, 56, 58, 60, 60 and 57. The map ([PR 99](https://github.com/jdreux/oblique/pull/99)): 60 for Shore and Skin at both sizes. Scroll, pinch and a turned dial work with made-up events, and so does the app's Back. By hand: number 9 | `oblique path projects.studies.skin` |
| Frame timing at 120 Hz | `ref_pan` holds about 60 fps, p99 about 18 ms. By eye: number 1 | `oblique live tests/reference_patches/ref_pan.py` |
| A named sound device | Opens (BlackHole), silent. With sound: number 10 | `UMBRA_DEVICE=BlackHole oblique live projects.umbra.patch` |
| Video export, errors in a running patch, remote control, profiler | Reported as working, no figures kept | `oblique profile projects.umbra.patch` |

Dropped from the list: the before-and-after bench of the half-float change, since that code is long replaced.

## 18. Edge on a machine

First by itself, in full screen:

```bash
oblique live projects.edge.patch --width 1920 --height 1080
```

Expected: 69 seconds through six scenes at a steady 60 fps, with sharp points and lines, then the slanted line alone.

Look at `all` above all (`oblique ctl scene.go name=all`): it ran at 42 fps before its cut became one pass. Expected: 60.

Then with the machine, `USB CONFIG` on `OVERBRIDGE`, and kick, hi-hat, rim, tom, drone, texture, string and effects on tracks
1 to 8 (or change `TRACKS` in the patch):

```bash
oblique live projects.edge.patch --width 1920 --height 1080 --audio device:tonverk
```

1. Mute all but one track at a time. Expected: each does what the table in `projects/edge/README.md` says, and nothing else.
2. Let it play. Expected: the scene changes on a kick, every 16 kicks. Stop the kick: within a second the line is alone.
3. Set `USB CONFIG` to `USB AUDIO/MIDI`. Expected: it still follows the music, from the mix.
4. With MIDI from the machine, change pattern. Expected: A01 to A06 bring up the six scenes, and the chosen one stays.
