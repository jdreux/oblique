# Live tests

What must still be tried on a real Mac, with a person watching or with real gear. Everything else is
tested without one. The order below is the one to follow; each block of tests is one sitting.

State on 2026-12-30, on an M1 Pro (macOS 26.5.2, 120 Hz display). When a test is done, tick it here with
the date and what you saw, and move it to [Done on the Mac](#done-on-the-mac) if nothing is left of it.
New Mac checks go here too (see [AGENTS.md](../AGENTS.md)).

## Still to do

Without gear, about an hour:

- [ ] 1. [Judder and frame rate](#1-judder-and-frame-rate)
- [ ] 2. [Dark gradients and sharpness](#2-dark-gradients-and-sharpness)
- [ ] 3. [Sound sync](#3-sound-sync)
- [ ] 4. [The studies in a window](#4-the-studies-in-a-window)
- [ ] 5. [Panel, stage keys and scenes](#5-panel-stage-keys-and-scenes)
- [ ] 6. [Editing while it plays](#6-editing-while-it-plays)

With Claude Code on the Mac:

- [ ] 7. [Building a patch together](#7-building-a-patch-together), with the gap in the sound when a loop turns
- [ ] 8. [Gate 2 with a native MCP client](#8-gate-2-with-a-native-mcp-client)
- [ ] 9. [Light path](#9-light-path)

With an audio interface, a MIDI controller and a second display:

- [ ] 10. [Live sound](#10-live-sound)
- [ ] 11. [MIDI controller](#11-midi-controller)
- [ ] 12. [Second display](#12-second-display)
- [ ] 13. [Pulling cables](#13-pulling-cables)
- [ ] 14. [Gate 4: the 60-minute rehearsal](#14-gate-4-the-60-minute-rehearsal)

With Elektron machines:

- [ ] 15. [Tonverk: clock, patterns, MIDI and Overbridge](#elektron-machine-clock-and-patterns)
- [ ] 16. [Syntakt](#16-syntakt)

Leaving the Mac alone for a little over an hour:

- [ ] 17. [Gate 3: the 60-minute soak](#17-gate-3-the-60-minute-soak)

If time is short, do 1, 3, 7, 14 and 15: they can change what gets built or stop a show.

## Before you start

```bash
cd ~/Documents/dev/oblique                 # or your checkout
git switch main && git pull                # `rework` until it is merged into `main`
source .venv/bin/activate
pip install -e '.[dev]'
```

Plug the Mac in and close heavy applications. Sound on. `q` twice in the panel ends a show, and closing the
window ends `oblique start`.

## 1. Judder and frame rate

```bash
oblique start tests/reference_patches/ref_pan.py --width 1920 --height 1080
oblique start projects.demo.demo_audio_file --width 1920 --height 1080
```

Watch each for a minute.

Expected: the stripes glide sideways without judder or tearing. The rings of the second move with the track.
Each ends with a line `Frame pacing: N intervals, p50 … ms, p99 … ms, N dropped`: p50 near 16.7 ms and hardly any
dropped. Note both lines. `ref_pan` measured about 60 fps here with p99 about 18 ms, but nobody has watched it.
The second ran at 41 fps before its effect was made faster and has not run in a window since.

If a 60 Hz display or projector is at hand, repeat the first there: only the 120 Hz screen has been tried.

## 2. Dark gradients and sharpness

```bash
oblique start projects.umbra.patch
oblique start projects.umbra.patch --pixel-density auto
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
oblique start projects.demo.demo_audio_file
```

Expected: the log shows `Output latency: …ms` and `Audio/video offset: N ms`, and the rings move with
the kick as heard, also after the change of output device (each uses its own offset).

## 4. The studies in a window

They were measured off screen only (3 to 10 ms a frame at 1080p). Give each a minute:

```bash
oblique live projects.studies.monument --width 1920 --height 1080     # then signal, shore, skin, colony
```

Expected: each starts without an error and stays near 60 fps in the panel's status line. `colony` is the
heaviest, and did not start on a Mac before its shader was fixed. Look at them as [blocks](blocks.md) to build
with, and note what looks wrong or cheap.

## 5. Panel, stage keys and scenes

### Panel

`a` shows a slider for every value.

```bash
oblique live projects.umbra.patch
```

For 10 minutes move sliders with the arrows, shift+arrows and by dragging, filter with `/`, save the patch
file a few times, once with a syntax error, and press `d`, `m` and `l`.

Expected: the sliders follow at once and the picture does not stutter. The status line shows `connected`,
fps, p99, dropped, audio and reload, and names the file and line of the error until the next good save.
The log stays readable. `q` twice ends the show and leaves the shell usable.

Then run `oblique start projects.demo.demo_audio_file` in one terminal and `oblique panel` in a second.
Close the window, then start it again.

Expected: the panel shows `disconnected`, then `connected` within 2 seconds of the new window. `ctrl+q`
closes only the panel. `kill -9` of an `oblique live` also ends its panel; `reset` if the terminal is left odd.

### Stage keys

```bash
oblique start projects.demo.demo_audio_file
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

Then run `oblique live projects.demo.demo_audio_file` and, with the terminal focused, press `b`, `b`,
`f`, `f`, `ctrl+p`, `b`, then `q` once, wait two seconds, and `q` twice.

Expected: the picture does the same as with the window's keys, and the status line shows BLACKOUT and
FROZEN while they last. The single `q` only logs a hint; the two in quick succession end the show.

### Scenes

```bash
oblique start projects.demo.demo_scenes:auto_patch --width 1920 --height 1080
```

Let it run for 5 minutes; it fades to the next scene every 10 seconds. Close the window.

Expected: every fade is smooth, also the first into each scene, and the frame summary logged on exit
reports 0 dropped frames.

Then `oblique live projects.demo.demo_scenes`: keys `1`, `2`, `3` in the panel fade between the
scenes, the status line names the scene, and `ctrl+p` returns to the first one.

## 6. Editing while it plays

```bash
cp projects/umbra/patch.py /tmp/umbra-before.py
cp oblique/modules/effects/shaders/bloom-grade.frag /tmp/bloom-before.frag
oblique live projects.umbra.patch
```

Move two sliders in the panel, then make 20 edits, saving after each: about ten in
`projects/umbra/patch.py` (such as adding `trail=0.9` or `flow=2.0` to `UmbraParams(...)`) and ten in
`oblique/modules/effects/shaders/bloom-grade.frag` (such as a factor on the final colour). Make one of
the Python edits a syntax error and one of the shader edits a misspelt name, and fix each with the
next edit.

Expected: every edit shows within half a second. The music never stops, clicks or starts over. The
sliders keep their values and the glowing trails go on through each reload; the flow under them may
jump, as Umbra starts its own clock afresh. Each of the two errors appears once in the panel's log with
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
2. Ask for options. Expected: `o` flips through them while the music plays, `k` keeps one, and the agent carries on
   from your choice without being told.
3. Press `n` and write a note about a moment. Expected: the agent answers to that moment.
4. Move a slider. Expected: the agent sees the value and writes it into the file, and the picture does not jump.
5. Press `t` for a take, change something, then `[` and `]`. Expected: both versions come back, files too.
6. Press `,` and some seconds later `.` to go round that passage; `c` ends it. **Listen to the turn**: the sound output
   is opened again each time, so a short gap is expected. Note how long it is, whether it clicks, and whether you
   could work with it. Expected: the picture turns with the sound.

What matters most is whether it feels like directing. Note where you waited, and what you had to say twice.
`rm -r projects/tryout` afterwards, or keep it.

## 8. Gate 2 with a native MCP client

Gate 2's MCP trial was run with a stand-in client (see [gates/gate2.md](gates/gate2.md)). From a
clean checkout, with `pip install -e '.[dev,mcp]'` done:

```bash
claude mcp add oblique -- "$(which oblique)" mcp
claude
```

In that new session ask: "Read the resource oblique://guide, then build the patch that
evals/gate2/brief.md asks for. Use only the oblique MCP tools for Oblique and your file editor for
the patch. Use existing modules only: no new module or shader, and no scripts." Deny any shell
command it asks for.

Expected: it names the patch, a check report with no errors and a contact sheet; the sheet answers
the brief; `git status` shows changes only under `projects/`. Add the result to trial 2 in
`docs/gates/gate2.md`. Then `claude mcp remove oblique` if it is no longer wanted.

The first command is not needed if the server is still there from 7. For shows that the client starts itself, run
`claude mcp remove oblique`, then `claude mcp add oblique -- "$(which oblique)" mcp --allow-live-control`, and ask it to start
`projects.demo.demo_audio_file`, set a value, grab a frame and stop the show. Expected: a window opens and plays with
sound, the value changes on screen, the frame shows it, and the window closes. Start it again and quit the client:
the show goes on, and `oblique ctl quit` ends it.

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
   the frames a second at the top right, at 640 x 360 and at 1920 x 1080 (**Drawn at**).
2. The same for `projects.studies.skin`, `projects.studies.shore` and the three of `projects.triptych`. Note the frames
   a second. The aim is 30 or more at one of the sizes.
3. Click in the path, then use the arrow keys. Expected: the chosen step follows the lines and moves large.
4. Press `f`. Expected: the chosen step alone fills the screen, sharp. Escape goes back.
5. Click in the track. Expected: picture and sound go there together.
6. Open the link in Safari and in Chrome. Expected: the same page in both.
7. With a controller connected, turn a knob. Expected: it appears in the row of inputs at the top and its line moves.
   Choose **kick** there. Expected: the steps it drives get a violet outline.
8. Press Ctrl-C in the terminal. Expected: it ends within a second or two, and the page says that the show has ended.

Then beside a show, `oblique live projects.umbra.patch --width 1920 --height 1080`: press `v` in the panel. Expected:
the page opens. Close it. Expected: the frame rate in the panel is back where it was, and the picture never stopped.

## 10. Live sound

`UMBRA_DEVICE` and `TRIPTYCH_DEVICE` opened a named device on the Mac, but no sound has gone through it.

```bash
oblique list-devices
UMBRA_DEVICE="<part of the interface's name>" oblique live projects.umbra.patch
```

Expected: status `audio ok`, and the picture follows what you play into the interface with no visible delay. It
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
headphones, claps and music move the picture with no visible delay, and the panel shows no error.

## 11. MIDI controller

Tested with a fake MIDI port only. With a controller plugged in:

```bash
oblique list-devices
oblique start projects.umbra.patch --log-level INFO
# in another terminal
oblique ctl midi.list
oblique ctl params.list | head -40
oblique ctl midi.learn key=grade.exposure      # then turn a knob, within 10 s
# repeat for three more keys and knobs
oblique ctl midi.list
oblique ctl quit
oblique start projects.umbra.patch             # again
```

Expected: the start log and `midi.list` name the controller under `devices`. Each learn adds a mapping
with that device, its channel and CC number. Turning a learned knob does nothing until it passes the
current value, then moves it smoothly, without steps or jumps. After the restart the four knobs still
work, and `projects/umbra/midi.json` holds them. Delete that file afterwards if the mappings are not
wanted. `oblique start projects.umbra.patch --midi nosuch` warns, names the inputs, and runs.

In `oblique live projects.umbra.patch`, focus a slider, press `M` (shift+m) and turn a knob within 10 s.
Expected: the status line shows `MIDI learn <key>: move a control`, then `MIDI CC <n> → <key>`, and the
slider follows the knob once the knob has passed its value. Press `M` again and wait: it shows
`MIDI learn <key> timed out`.

`projects.demo.demo_midi` needs no gear, only the Mac's own MIDI bus. Turn on `IAC Driver` in Audio MIDI Setup and run
`oblique start projects.demo.demo_midi`. Expected: it opens; with the driver off it ends with an error that says to
turn it on.

## 12. Second display

Connect a projector or second display, leave the panel on the laptop, and from the repository root:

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
   the panel's log says `Monitor '<name>' was disconnected`. Sound does not stop.
5. `oblique start projects.demo.demo_audio_file --fullscreen --monitor nosuch` exits with
   `error[USAGE_ERROR]` and the names of the connected displays.

Also on the Retina screen, `--fullscreen --pixel-density auto` (no `--monitor`) is sharp and fills
the whole screen.

## 13. Pulling cables

Needs an audio interface and a MIDI controller. Save this as `/tmp/s8_patch.py`, replacing
`Scarlett` with part of your interface's name:

```python
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_device_input import audio_device_like
from oblique.modules.audio_reactive.circle_echo import CircleEcho, CircleEchoParams
from oblique.processing.fft_bands import FFTBands


def patch(width, height):
    audio = audio_device_like("Scarlett", chunk_size=256)
    rings = CircleEcho(CircleEchoParams(width, height), FFTBands(audio))
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: rings)
```

1. `oblique live /tmp/s8_patch.py`, play music into the interface and turn the output monitor down
   (the input is played back to the default output). Expected: the picture moves, status `audio ok`.
2. Pull the interface's cable. Expected within 1 s: `audio lost` in yellow, the picture keeps
   drawing and settles; no traceback, no frozen window.
3. Wait 30 s, plug it back in. Expected within 2 s (at most 10 s if a warning in the log shows that
   another stream was working): `audio ok`, the picture follows the music again.
4. Unplug the MIDI controller. Expected within 2 s: `MIDI lost: <name>`. Plug it in: the text goes,
   and a mapped knob works again without learning.
5. Quit, unplug both, start again. Expected: the show starts with `audio lost`, then both come back
   when plugged in. With `--audio-required` instead it exits with an error naming the pattern.
6. `oblique live projects.demo.demo_audio_file` with the interface as the system's output. Pull it.
   Expected: sound moves to the built-in output within about 3 s and the picture never stops.
   Note whether it did: CoreAudio may move a stream by itself or keep writing to nothing.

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

1. Press play. Expected: the panel's status line shows the device, about `126.0 BPM` and, after a pattern
   change, the pattern. The rings and the lit step move with the metronome, and the first step falls on beat one.
2. Change to A02, then A03, then A01. Expected: `steps`, `rounds`, `orbit`, each at the pattern change.
3. Turn the tempo to 140. Expected: the picture is back on the beat within about a second.
4. Stop, then play. Expected: the picture holds, then starts again from bar one.
5. Pull the cable while it plays, and plug it in again. Expected: the picture goes on at the same tempo,
   the panel says `clock lost`, and then it is on the beat again.
6. For the Tonverk: set `USB CONFIG` to `OVERBRIDGE` and note whether its MIDI input is still in `oblique list-devices`.
   If it is, take the second cable out of step 1 of elektron.md.
7. With the Tonverk already playing, start the show. Expected: the picture is on the beat within a second. Bar one may be
   wrong until you press stop and play on the Tonverk.
8. With `PROG CH SEND` on `ON TIME`, change pattern while it plays. Expected: the scene starts to change as the new pattern
   starts, not a bar early. Note any delay that you can see.
9. Let one pattern (A02) play for 10 minutes. Expected: the lit step in `steps` is still on the beat, and the panel never
   says `clock lost`.
10. Put a MIDI machine on a Bus or a Send FX track, with trigs on it, and its output on the USB port. Run
    `oblique ctl midi.learn action=blackout` and let a trig play. Expected: the note arrives and toggles the blackout, and
    the track's effects still sound. The manual says that both work together; nobody has tried it. `midi.list` shows the
    channel and note. `oblique ctl midi.unmap action=blackout` takes the mapping away.

Note for step 1: `tonverk` is a guess at the name of the MIDI input. Write down the name that `oblique list-devices` shows.

## 16. Syntakt

Only with a Syntakt, in Overbridge mode:

```bash
oblique start projects.demo.demo_syntakt
```

Expected: it opens the machine by itself, and the circles follow its separate tracks. Without one it ends with
`No Syntakt available`.

## 17. Gate 3: the 60-minute soak

From the repository root, with the packages up to date (`pip install -e '.[dev]'`),
on a display of at least 1920x1080 points, with sound on, the Mac plugged in and kept awake:

```bash
caffeinate -dims tools/gate3.sh --mac
```

It takes a little over an hour: the bench suite at 1920x1080, the 100-reload and faulty-patch tests,
then 60 minutes of Umbra in a window, its test track repeating (`UMBRA_TRACK=<file>` plays another),
reloading once a minute. Keep the window visible.

Expected: five `PASS` lines and exit status 0. The music never stops. In the soak's
`summary.json` (in `soak/` under the folder printed last) `size` is `1920x1080`, `errors` is empty and `frames` is
about 216,000 at 60 fps. Record the lines and the numbers in [gates/gate3.md](gates/gate3.md) and
attach `samples.csv`.

The soak alone:

```bash
python tools/soak.py --patch projects.umbra.patch --minutes 60 --size 1920x1080 --reload-every 60
```

What the first try showed (25 of 60 minutes, [gates/gate3.md](gates/gate3.md)):

- The built-in display is 1800 points wide, so macOS shrank the window and `size` was `1800x1080`. For `1920x1080` make a
  second display the main one first (System Settings, Displays).
- The `targets` rule failed on one sample during the first reload, with 15 targets for a moment and 10 before and after.
  It may do so again. If it is the only FAIL and `samples.csv` goes back to 10, note that: it is a fault of the rule.
- Speed fell to 33 to 44 fps for 20 seconds, cause unknown. Look whether `samples.csv` shows such a dip again.

## Done on the Mac

On 2026-12-30, by an agent on the Mac unless it says otherwise. Do one again only when the code behind it changes.

| Check | Result | Again with |
| --- | --- | --- |
| Install and test suite, with golden frames, control socket, MCP server and `check` | 1,489 passed, none skipped, before the building blocks. With them all but one, which was fixed and passes ([PR 73](https://github.com/jdreux/oblique/pull/73)) | `python -m pytest` |
| Mac golden frames | Committed. Redrawn for `ref_chain` and `TransformModule` | `python -m oblique.testing.golden --update`, look at them, commit |
| Halo, Morphogen, Sounding and Umbra in a window at 1080p | About 60 fps for a minute each, 2 to 5 frames dropped | `oblique live projects.triptych.halo.patch --width 1920 --height 1080` |
| Bench at 1080p | Every reference patch and Umbra under 10 ms at p99; taken before the fixes of [PR 72](https://github.com/jdreux/oblique/pull/72) | `oblique bench --suite --size 1920x1080 --output docs/bench/baseline-mac.json` |
| Studies at 1080p, off screen | 3.2 to 10.4 ms a frame | `oblique bench projects.studies.colony --size 1920x1080` |
| 100 reloads, and a patch that throws | Both pass | `tools/gate3.sh --mac` |
| Frame timing at 120 Hz | `ref_pan` holds about 60 fps, p99 about 18 ms. By eye: number 1 | `oblique start tests/reference_patches/ref_pan.py` |
| A named sound device | Opens (BlackHole), silent. With sound: number 10 | `UMBRA_DEVICE=BlackHole oblique live projects.umbra.patch` |
| Video export, errors in a running patch, remote control, profiler | Reported as working, no figures kept | `oblique profile projects.umbra.patch` |

Dropped from the list: the before-and-after bench of the half-float change, since that code is long replaced.
