# Mac checks

Checks that need a Mac, recorded by each rework package with exact commands and expected
results. See "Until the rework is merged" in [AGENTS.md](../AGENTS.md).

## F6 · One `oblique` package

From the repository root. The reinstall is needed because the console script moved.

```bash
find . -name __pycache__ -type d -not -path './.venv/*' -exec rm -rf {} +
[ -d .oblique ] && python3 tools/migrate_imports.py .oblique   # a REPL patch saved before the move
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
oblique live projects.demo.demo_audio_file
```

Expected: the render window and the control panel in the terminal both open, the demo moves with the
test track, and the panel shows no import error. Press `q` to quit.

`demo_audio_file` registers no sliders, so check the slider with Umbra:

```bash
oblique live projects.umbra.patch
```

Expected: the panel lists the `umbra` and `grade` groups, and moving a slider changes the picture.

## F7 · Golden frames

From the repository root, in the environment from F6. Only the `llvmpipe` frames are committed;
the Mac ones have to be made on a Mac.

```bash
python -m oblique.testing.golden --update
open tests/golden/mac
python -m pytest tests/test_golden.py
```

Expected: the update prints 21 paths under `tests/golden/mac/` (frames 0, 15 and 45 of seven
patches). Look at the images: none is blank or visibly broken, and they match their counterparts in
`tests/golden/llvmpipe/` apart from small shading differences. Commit `tests/golden/mac/`; then
`tests/test_golden.py` passes.

## F8 · Benchmark command

From the repository root, plugged in and with other heavy applications closed.

```bash
oblique bench --suite --size 1920x1080 --output docs/bench/baseline-mac.json
```

Expected: the command ends without an error, prints eight patches (seven references and
`projects.umbra.patch`) and writes the file. Each `renderer` names the Apple GPU, not `llvmpipe`.
`gl_objects_per_frame` is 0 for each patch; the
times are not comparable with `docs/bench/baseline-llvmpipe.json`. Commit `docs/bench/baseline-mac.json`.

## Phase 1 · Sound and picture

From the repository root, in the environment from F6, with `brew install ffmpeg` done. Run F7
first if `tests/golden/mac/` is older than this phase: `ref_audio` changed and `ref_click` is new.

```bash
tools/gate1.sh
```

Expected: five lines, each starting with `PASS`, in about a minute, and exit status 0.

```bash
oblique live projects.demo.demo_audio_file
```

Expected: the test track plays, the rings move with it, and the panel shows no import error. Press
`q` to quit.

A live input needs a patch that opens one. Wear headphones, as `oblique live` plays what it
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

```bash
oblique render projects.umbra.patch --audio test:groove --duration 20 --fps 30 --width 1280 --height 720 --output /tmp/umbra.mp4
open -a "QuickTime Player" /tmp/umbra.mp4
```

Expected: QuickTime plays 20 seconds with sound, and from 7.6 s, where the kick comes in, the
picture pulses with it.

## E1 · One frame loop that survives errors

From the repository root, in the environment from F6. The test track ends after 47
seconds; what follows the music then comes to rest.

```bash
oblique start projects.demo.demo_rotating_cube
oblique live projects.demo.demo_audio_file
```

Expected: run each for 5 minutes. Both windows open and move, both play the test track, neither
logs an error, and closing the window (or `q` in the panel) ends the command.

```bash
oblique start tests/reference_patches/ref_faulty.py
oblique live tests/reference_patches/ref_faulty.py
```

Expected: a cube turns, stands still from 5 to 8 seconds with its last picture on screen (no black
or white flash), then turns again. Each run shows exactly one error, `error[PATCH_TICK_FAILED]`
at `ref_faulty.py:12`: in the terminal for `start`, in the panel's log for `live`.

## A1 · Shader errors with Apple's driver

The test for Apple's message format uses a written-out example, so confirm it against the real
driver. From the repository root:

```bash
printf 'float shade() {\n    return missing;\n}\n' > /tmp/a1_common.glsl
printf '#version 330 core\n#include "a1_common.glsl"\nout vec4 c;\nvoid main() { c = vec4(shade()); }\n' > /tmp/a1_top.frag
python -c "
from oblique.core import renderer
from oblique.core.gl_context import create_headless_context
try:
    renderer.render_fullscreen_quad(create_headless_context(), '/tmp/a1_top.frag', {})
except Exception as e:
    print(e.code, e.file, e.line, e.details['errors'])
"
```

Expected: `SHADER_COMPILE /tmp/a1_common.glsl 2` (or `/private/tmp/...`), with a non-empty list.

## E3 · Half-float targets and render scale

From the repository root. First the bench, before and after, on the same machine:

```bash
git checkout bd00799   # rework before E3
oblique bench --suite --size 1920x1080 --output /tmp/e3-before.json
git checkout rework
oblique bench --suite --size 1920x1080 --output /tmp/e3-after.json --compare /tmp/e3-before.json
```

Expected: both files are attached to the pull request, and `texture_bytes` of
`projects.umbra.patch` is about half of before.

```bash
oblique start projects.umbra.patch
oblique start projects.umbra.patch --pixel-density auto
oblique live projects.umbra.patch --width 1920 --height 1080 --render-scale 0.5
```

Expected: watch each for 2 minutes. The dark gradients show no banding. The first command draws
800x600 and the window scales it up smoothly; the second draws 1600x1200 on a Retina screen and
is as sharp as before this change; the third draws 960x540. Resizing a window keeps the
picture's proportions and fills the window, and no extra window flashes up at start.

## A3 · Frame times in `oblique check`

The SLOW rule is skipped on a software renderer. From the repository root:

```bash
for p in tests/reference_patches/ref_{audio,chain,click,feedback,generative,nested,shared}.py projects.umbra.patch; do
    oblique check $p --json | python -c "import json,sys; r=json.load(sys.stdin)['result']; print(r['status'], r['stats']['frame_ms_1080p_p95'], [f['code'] for f in r['findings']])"
done
python -m pytest tests/toolkit/test_check.py
```

Expected: every line has a number for the 1080p frame time and no `error` status, SLOW appears only
where that number is over 16.7, and the tests pass.

## E4 · Frame pacing

From the repository root, in the environment from F6, on a 60 Hz display (or a ProMotion display set
to 60 Hz), with other heavy applications closed. Keep the window visible.

```bash
oblique start projects.demo.demo_audio_file --width 1920 --height 1080
```

Expected: close the window after 60 seconds. The test track plays, the rings move with it, and the
last lines include `Frame pacing: N intervals, p50 … ms, p99 … ms, 0 dropped` with N near 3600, p50
near 16.7 and p99 under 18. Note a non-zero count and how it grows (run a second time for 120 s).

```bash
oblique start tests/reference_patches/ref_pan.py --width 1920 --height 1080
oblique start tests/reference_patches/ref_pan.py --width 1920 --height 1080 --fps 30
oblique start tests/reference_patches/ref_pan.py --width 1920 --height 1080 --no-vsync
```

Expected: in the first run the stripes glide sideways with no judder or tearing for a minute. With
`--fps 30` they move in even, coarser steps, p50 is near 33.3 ms and nothing is dropped. With
`--no-vsync` p50 is near 16.7 ms; tearing may show.

```bash
oblique live projects.demo.demo_audio_file
```

Expected: the panel shows p50, p99 and dropped. After the track ends (47 s) the picture keeps
moving, with what follows the music at rest, and no error appears.

## E5 · Profiler on Apple's timer queries

The container's software renderer is timed with `ctx.finish()`, so the timer queries have not been
checked on a real GPU. From the repository root:

```bash
oblique profile projects.umbra.patch
oblique profile projects.umbra.patch --json > umbra-profile.json
oblique bench projects.umbra.patch
```

Expected: rows for `umbra` `flow` and `main`, `bloom_grade` `bloom0` to `bloom4` and `grade`, and
`engine` `present`, each with a `gpu ms` above 0 and below the frame time. Their sum is close to
(within 20% of) the `frame ms` p50 less the `cpu ms` total. `frame ms` p50 is close to that of
`oblique bench`. Attach the first output and `umbra-profile.json` to the pull request. If the passes
read 0 or their sum is far off, note it: queries then cannot be trusted on this driver.

## E7 · Audio latency compensation

From the repository root, in the environment from F6. Do this once on the built-in speakers and once
with an external audio interface chosen as the system output. If you already have
`~/.config/oblique/config.toml`, copy it first.

```bash
oblique calibrate
```

Expected: a black window, a click twice a second and a white flash on each; the title and terminal
show the offset. Press Right (or Up) if the flash comes after the click, Left (or Down) if it comes
before, until they coincide; the flash moves in 5 ms steps. Press Enter. The command prints
`Offset for '<device>': N ms, saved to ….config/oblique/config.toml.` Run it again: it starts at N.
Press Esc: it prints `not saved` and the file is unchanged. Record both devices' offsets in the pull
request.

```bash
oblique start projects.demo.demo_audio_file
```

Expected: the log shows `Output latency: …ms` and `Audio/video offset: N ms`, and the rings move with
the kick as heard, also after the change of output device (each uses its own offset).

## A6 · Values set from outside the patch

From the repository root, in the environment from F6:

```bash
oblique live projects.umbra.patch --set umbra.palette=2
```

Expected: the picture is in the bone palette, and the panel lists `umbra` and `grade` with the
`palette` slider at 2. Move `exposure`, then save `projects/umbra/patch.py` unchanged
(`touch projects/umbra/patch.py`): after the reload both sliders and the picture stay as they were.

## E6 · Safe hot reload

From the repository root, in the environment from F6, with sound on and an editor open next to the
window:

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

## A9 · MCP server with a Mac's OpenGL

The server draws on a worker thread with a standalone context, which has only been run on Linux.
From the repository root:

```bash
pip install -e '.[dev]'
python -m pytest tests/toolkit/test_mcp.py
claude mcp add oblique -- "$(which oblique)" mcp
```

Expected: all tests pass. In a new Claude Code session started here, asking for a contact sheet of
`projects.umbra.patch` on `test:groove` shows the picture.

## E8 · Soak and leak tests

From the repository root, in the environment from F6 (`pip install -e '.[dev]'` again, for psutil),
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

## S1 · Fullscreen on a chosen display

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

## S2 · Control socket

Tested on Linux only. While `oblique start projects.umbra.patch` runs, in another terminal:

```bash
python -m pytest tests/control
oblique ctl --list
oblique ctl params.set key=grade.exposure value=1.8 ramp_s=2
oblique ctl frame.grab path=/tmp/now.png && open /tmp/now.png
oblique ctl quit
ls ~/.oblique/run
```

Expected: all tests pass. The list has one show. The picture brightens over 2 seconds without a hitch, the
PNG looks like the window, `quit` closes the window, and the folder is empty.

## A10 · Gate 2 with a native MCP client

Gate 2's MCP trial was run with a stand-in client (see [gates/gate2.md](gates/gate2.md)). From a
clean checkout, in the environment from F6 with `pip install -e '.[dev,mcp]'` done:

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

## S3 · Panel on the socket, hardened

The panel was run in the container on a pseudo terminal, not in a Mac terminal. From the repository:

```bash
oblique live projects.demo.demo_audio_file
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

## S10 · MCP tools for a running show

The container proves the tools against headless shows and a window on Xvfb. On a Mac, check that a
show started by an MCP client opens a window you can see:

```bash
claude mcp add oblique -- "$PWD/.venv/bin/oblique" mcp --workdir "$PWD" --allow-live-control
```

Ask the client to start `projects.demo.demo_audio_file`, set a value, grab a frame and stop the show.

Expected: a window opens and plays with sound, the value changes on screen, the frame shows it, and
the window closes on stop. Ask it to start the show again and quit the client: the show goes on, and
`oblique ctl quit` ends it.

## S4 · MIDI with learn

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

## S7 · Blackout, freeze and panic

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

## S8 · Device recovery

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

## S6 · Scenes and crossfades

```bash
oblique start projects.demo.demo_scenes:auto_patch --width 1920 --height 1080
```

Let it run for 5 minutes; it fades to the next scene every 10 seconds. Close the window.

Expected: every fade is smooth, also the first into each scene, and the frame summary logged on exit
reports 0 dropped frames.

Then `oblique live projects.demo.demo_scenes`: keys `1`, `2`, `3` in the panel fade between the
scenes, the status line names the scene, and `ctrl+p` returns to the first one.

## S9 · Rehearsal script and checklist

From the repository root, in the environment from F6, with a sound card and a MIDI controller plugged
in, and the second display connected. The full run is Gate 4: follow [docs/stage-checklist.md](stage-checklist.md).

```bash
oblique live projects.umbra.patch --width 1920 --height 1080 --fullscreen --monitor "<part of name>" --midi all
oblique ctl --list                                  # in a second terminal: the PID of the show
python tools/rehearsal.py --session <PID> --minutes 60
```

Expected: the script prints the nine manual items, runs for an hour, asks each one at the end with
`[y]es / [n]o / [s]kip`, and writes `docs/gates/gate4.md` and `.oblique/rehearsal/<time>/samples.csv`.
Gate 4 passes when all ten rows read PASS. A `NOT RUN` row was not checked; a `FAIL` row names the
package that owns it. Commit the results file only from a run you watched.

Expected for the script's own checks: `python -m pytest tests/test_rehearsal.py` passes on the Mac too.

## Elektron machine: clock and patterns

With a Tonverk or another Elektron machine set up as [elektron.md](elektron.md) says, `BPM 126`, and patterns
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
