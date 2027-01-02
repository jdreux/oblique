# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Setup

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install --editable '.[dev]'
```

Python 3.11 or newer is required.

All library code is in the `oblique` package; `projects/`, `tests/`, `tools/` and `docs/` sit
beside it. Patch authors can import the common names directly from `oblique`
(`from oblique import ObliquePatch, BaseAVModule, ...`; see `oblique.__all__`). To convert a
patch written against the old top-level packages, run
`python tools/migrate_imports.py <file or directory>`.

### Linux (containers and CI)

```bash
sudo apt-get install -y libasound2-dev libportaudio2 libegl1 libgl1-mesa-dri xvfb ffmpeg
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
export LIBGL_ALWAYS_SOFTWARE=1 OBLIQUE_REQUIRE_GPU=1
python tools/checks.py
```

`libasound2-dev` is needed to build `python-rtmidi`. `oblique render` and the graphics tests
also work without a display (EGL); `xvfb-run` is needed for windowed commands.
`OBLIQUE_REQUIRE_GPU=1` turns a missing GPU context into a test failure instead of a skip.

## Patch edits

A change that stays inside one patch's folder under `projects/` takes the fast way. Everything else, such as a
change to `oblique/`, `macos/` or a file that several patches use, takes the normal way with tests and a pull request.

1. **Edit where the show runs.** Oblique.app and `oblique live` play the files of their checkout and take over an edit in
   about a second. On the artist's computer, edit that checkout, not a clone or a worktree of it.
2. **Show first.** No tests, lint, render, video, commit, pull request or install before the artist has seen the change. The reload
   is the check: a broken edit leaves the last good picture and gives the error. How to read it, and what it does
   not cover: [the fast loop](docs/building-together.md#the-fast-loop).
3. **When the artist keeps it,** run `oblique check <patch> --duration 24` and the patch's own test file if it has one, such as
   `python -m pytest tests/test_edge.py`, while you go on with the next change. Do not run `tools/checks.py`:
   a change inside one patch's folder does not touch what the other tests cover.
4. **Commit once, at the end of the session,** in that checkout and on the branch it is on, with only the files of the patch and its
   test. Look at `git status` first, and leave changes that are not yours. Push the commit to a branch of its own
   (`git push origin HEAD:refs/heads/patch-<name>-<date>`) and open a pull request. Merge it with a merge
   commit, never a squash, so that **Update Oblique** can move the checkout forward afterwards.

The test file of a patch checks that it plays through without errors or flashing. Do not write tests for how it
looks, or for values that the artist will change.

## Tests

There are two suites. **Core** is the default, and is what to run before a commit or a merge of anything but a patch edit: rendering
and golden frames, sound sync, reload, live control, the toolkit and errors. **Extended** adds
the slow and the exhaustive: every reference patch, recipe, study and catalogue picture, every value of
every module, the minute of soak and the speed limits. It runs only before a major release, such as
`rework` becoming `main`. A run of the core suite says how many extended tests it left out.

A new test is core unless it takes more than about 3 seconds in a container, repeats for every module or
patch what one case already shows, or measures speed. Then mark it `@pytest.mark.extended`, or name the
cases that stay in core with `core_only` from `tests/utils/suites.py`. A test that alone guards a running
show stays in core however long it takes.

## Commands

To work on a patch with the artist, who directs, follow [docs/building-together.md](docs/building-together.md).
[docs/agent-guide.md](docs/agent-guide.md) has the tools and how patches work.

### Tools

One function each in `oblique/toolkit/`; `oblique tools` lists them. Each is also an MCP tool of the
same name. The heading of each group is the tool's name and summary.

```bash
# bench: Measure the frame time and GL allocations of a patch.
# p50/p95/p99/max, fps, CPU ms, GL objects per frame, texture bytes
oblique bench projects.demo.demo_audio_file
oblique bench tests/reference_patches/ref_chain.py --frames 60 --size 640x360 --json
# The reference patches and Umbra into one file (default bench.json); --compare prints changes
oblique bench --suite --size 640x360 --output /tmp/new.json --compare docs/bench/baseline-llvmpipe.json

# catalog: Show every module in a picture, with its values.
# Writes docs/catalog/ (index.md, catalog.json, <Name>.png). Rebuild it after adding or changing a
# module; describe returns the module's picture from there
oblique catalog
oblique catalog --out-dir /tmp/catalog --json

# check_patch: Say whether a patch is sound, and what is wrong when it is not.
# Loads, compiles and renders it on test:groove. Exit 1 on status fail; --strict counts warnings as
# failures. Findings carry code, severity, hint, file and line
oblique check projects.demo.demo_audio_file
oblique check tests/reference_patches/ref_chain.py --duration 2 --strict --json

# compare: Render two patches on the same moments and show them side by side.
# A above B (6 frames a row, twice), and B minus A in brightness, saturation, edges, motion and audio
# correlation. git:<rev>:<patch> takes the patch and the project's own files from that revision
oblique compare projects.umbra.patch projects.umbra.patch --audio test:groove --set-b grade.exposure=0.8
oblique compare git:HEAD~1:projects.umbra.patch projects.umbra.patch --audio test:groove --json

# contact_sheet: Render a patch over time into one image.
# 24 cells over the audio (at most 60 s, 8 s without audio), with loudness, kicks and cell times under
# each row, and measurements. --bursts adds strips of 8 consecutive frames, at a time or at two kicks
oblique sheet projects.demo.demo_audio_file --audio test:groove
oblique sheet projects.umbra.patch --audio test:groove --start 8 --duration 12 --bursts kicks --bursts 9.5 --json

# critique: Show a patch over time and up close, and check it for faults such as clipping and flashing.
# Contact sheet, two bursts and fault checks (docs/look/README.md); no score, no model is called
oblique critique projects.umbra.patch
oblique critique projects.umbra.patch --start 8 --duration 12 --json

# describe_module: Show everything about one module: parameters, inputs and shader.
oblique describe CalabiYau
oblique describe CalabiYau --json
oblique describe projects/studies/skin.py#bone   # one module of a patch, by its path: also the line that makes it, and its values

# light_path: Show what each module of a patch adds: its pictures, joined by lines.
# One moment (--t) as a path, light flowing down. Violet: what the sound moves. --module also saves one still
oblique light-path projects.studies.skin
oblique light-path projects.umbra.patch --audio test:groove --t 12 --module umbra --json

# list_machines: List the Elektron machines and the names of their channels.
oblique list-machines
oblique list-machines --machine tonverk --json

# list_modules: List the available visual modules.
oblique list-modules
oblique list-modules --all   # also the experimental modules, hidden otherwise
oblique list-modules --json --tag audio-reactive --category effects

# list_params: List the values of a patch that --set can change, with their ranges.
oblique params projects.umbra.patch

# profile: Show which pass of a patch costs the time.
# GPU time per pass, CPU time, frame time percentiles, texture bytes (5 s at 1920x1080)
oblique profile projects.umbra.patch
oblique profile tests/reference_patches/ref_chain.py --duration 2 --width 640 --height 360 --json

# Scenes: patches with several looks (oblique ctl scene.go name=drift; :auto_patch fades every 10 s)
oblique live projects.demo.demo_scenes
oblique render projects.demo.demo_scenes --scene drift --t 4 --output /tmp/drift.png
oblique sheet projects.demo.demo_scenes --scenes all   # one row per scene; check takes --scene too

# render_frame: Render one frame of a patch to an image and measure it.
# 480x270 unless --width/--height say otherwise. Without --output the file goes into a new folder under
# .oblique/out/, and its path is printed. The audio demos play a synthesised test track;
# OBLIQUE_DEMO_TRACK=<file> overrides it
oblique render projects.demo.demo_audio_file --t 1.0
oblique render projects.demo.demo_audio_file --t 1.0 --output /tmp/frame.png --width 1280 --height 720
oblique render projects.demo.demo_audio_file --t 1.0 --inspect   # print stats without saving
oblique render projects.demo.demo_audio_file --t 30 --audio test:groove --inspect
oblique render projects.umbra.patch --t 5 --set grade.exposure=1.5 --set umbra.palette=2
oblique render projects.umbra.patch --t 5 --params look.json   # {"grade.exposure": 1.5}; also on live
oblique render projects.demo.demo_audio_file --t 1.0 --debug --inspect   # report uniform mismatches

# render_video: Render a stretch of a patch to a video with its sound, or to PNG frames.
# The same command with --duration or --frames. Video needs ffmpeg; --no-audio for picture only
oblique render projects.demo.demo_audio_file --duration 3 --fps 30 --output /tmp/preview.mp4
oblique render projects.demo.demo_audio_file --duration 3 --fps 10 --output-dir /tmp/frames/
oblique render projects.demo.demo_audio_file --start 28 --duration 2 --audio test:groove --output-dir /tmp/frames/

# scaffold: Make a patch or a module from a template that already passes the checks.
# Templates: basic, audio, elektron, feedback. Existing files are never overwritten. A module goes to
# oblique/modules/<category>/, a patch to projects/
oblique new patch my_patch --template audio
oblique new module Halo --category generative
```

```bash
# Building together (docs/building-together.md). They write to sketchbook/<patch>/ beside the patch
# sketchbook: Show the takes and the journal of a patch: what was tried, said and chosen.
oblique sketchbook projects.umbra.patch
# note: Write into the journal of a patch.
oblique note projects.umbra.patch "colder, more empty space"
# take_save: Keep the patch as it is now as a take, to compare with or go back to.
oblique take projects.umbra.patch --note "thin lines" --t 12
# take_restore: Put the files of a patch back as they were in a take.
oblique take-restore projects.umbra.patch 3
# variations: Render several options of a patch side by side, to choose from.
# A row per option, "name: key=value, key=value" or "name: <patch>"; take:<n>:<patch> is a patch here and in compare
oblique variations projects.umbra.patch --start 8 --duration 8 "dim: grade.exposure=-1" "before: take:3:projects.umbra.patch"
```

Running shows, as tools only (no command; `oblique ctl` covers the shell). Each takes the `session`
that live_sessions or live_start returns. The write tools need a show opened with `--with-agent`, or
`oblique mcp --allow-live-control`:

```bash
# live_sessions: List the running shows.
# live_get_params: List the values of a running show.
# live_grab_frame: See the picture of a running show.
# live_stats: Read the frame times and audio state of a running show.
# live_machines: List the Elektron channels that a running show hears.
# live_set_param: Set a value of a running show. Needs the artist's leave.
# live_reload: Make a running show load its files again. Needs the artist's leave.
# live_scene_go: Change the scene of a running show. Needs the artist's leave.
# live_preset_load: Load a preset in a running show. Needs the artist's leave.
# live_start: Start a show in its own window and process. Needs --allow-live-control.
# live_stop: Stop a show that live_start of this server started. Needs the artist's leave.
# live_watch: See a few seconds of a running show as a strip of frames.
# live_feedback: Read what the artist said, chose and set in a running show, and wait for it.
# live_offer: Put options up for the artist to flip through while the music plays. Needs the artist's leave.
# live_reset_params: Let the patch's files decide values again. Needs the artist's leave.
# live_take_save: Keep what a running show draws as a take: files, set values and picture. Needs the artist's leave.
# live_take_go: Go to a take in a running show, files and values. Needs the artist's leave.
# live_loop: Go round a passage of the track in a running show, or stop that. Needs the artist's leave.
```

Any command takes `--json`: one JSON object on standard output, the result or the error, with logs
on standard error. `--debug` adds the traceback of a failure.

### Running a patch

```bash
# A window that reloads the patch and its shaders when files change. 'oblique start' is another name for it
oblique live projects.demo.demo_audio_file
oblique live                                            # the sandbox patch, .oblique/repl_patch.py
oblique live projects.umbra.patch --with-agent   # build together: the MCP server's agent may change this show
oblique live projects.umbra.patch --width 1920 --height 1080 --fps 60
oblique live projects.umbra.patch --no-hot-reload-python --no-hot-reload-shaders   # leave the files alone
oblique live projects.demo.demo_audio_file --no-vsync   # pace by a timer, not the display
oblique calibrate                                       # line a flash up with a click, store the offset
oblique live projects.demo.demo_audio_file --av-offset-ms 20   # picture 20 ms earlier, this run only
# Pixels drawn: density auto|1|2 (default 1), scale 0.25 to 2.0 (default 1.0)
oblique live projects.demo.demo_audio_file --pixel-density auto --render-scale 0.5
oblique live projects.demo.demo_audio_file --dry-run   # inspect config without launching
oblique live projects.demo.demo_audio_file --debug
oblique live my_project.live:build_patch   # custom factory (module:function)
# Fill a display: --monitor takes an index or part of a name ('oblique list-monitors')
oblique live projects.demo.demo_audio_file --fullscreen --monitor 1

# Read and steer a running show from another shell (docs/control-protocol.md; --no-control turns it off)
oblique ctl --list
oblique ctl params.set key=grade.exposure value=1.4 ramp_s=2   # the show started last, or --session PID
oblique ctl frame.grab path=now.png --json
oblique ctl --as agent params.set key=grade.exposure value=1.4   # what an agent uses: only on a show with --with-agent
oblique ctl midi.learn key=grade.exposure                     # then move a knob; kept in midi.json beside the patch
oblique live projects.umbra.patch --midi launch               # MIDI inputs: part of a name, all (default) or none
oblique ctl subscribe events=status,error,log                  # prints events until interrupted

oblique live projects.demo.demo_clock --midi tonverk          # follow its clock; its patterns pick the scenes (docs/elektron.md)

# Presets: values saved under a name in presets/<name>.json beside the patch
oblique ctl preset.save name=warm slot=1
oblique ctl preset.load name=warm morph_s=4
oblique live projects.umbra.patch --preset warm     # also render, sheet and check; --set wins
```

### Other commands

```bash
# The light path in the browser, live: every module's picture, its values and what moves it. Served to this
# computer only, until Ctrl-C. Arrow keys follow the lines, f shows the chosen module full screen, ? lists the keys
oblique path projects.umbra.patch                 # play a patch without a window, with sound, drawn 640 wide
oblique path                                      # follow the running show
oblique live projects.umbra.patch --path          # both at once
oblique path projects.studies.skin --t 12 --no-browser   # begin there; only print the link

# The same in a Mac app, with a list to open patches from (macos/README.md)
macos/build.sh

# The tools, with the JSON Schema of their parameters
oblique tools
oblique tools --json

# The tools as an MCP server over stdio (extra: pip install -e '.[mcp]'). See docs/mcp.md
oblique mcp
oblique mcp --workdir .
oblique mcp --time-limit 1800      # seconds one call may take (default 600)
oblique mcp --allow-live-control   # the live_* tools may change running shows, and start and stop their own

# Audio/MIDI devices and displays
oblique list-devices
oblique list-monitors

# Lint, format and the core tests, over several processes: before every commit and merge
python tools/checks.py
python tools/checks.py --extended   # and the extended tests: before a major release

# Tests. Always `python -m pytest`, never a bare `pytest` from the system path
python -m pytest              # the core suite, in one process
python -m pytest --extended   # core and extended
python -m pytest tests/test_headless_renderer.py -v   # GPU/headless tests only
python -m pytest --cov

# Gate 1: determinism, click sync, video sound, no wall clock (run in the virtual environment)
tools/gate1.sh

# Packaging: build the wheel, install it in a fresh environment and use it outside the checkout
python tools/wheel_smoke.py                      # --python python3.11 for another interpreter

# Gate 3: bench suite, 100 reloads, a patch that throws, and a soak. --mac runs the 20-minute one
tools/gate3.sh

# Soak: run a patch for long, reloading it, and judge memory, render targets and errors
# (CSV and summary.json in .oblique/soak/<date-time>/). --headless: off screen, without sound
python tools/soak.py --patch projects.umbra.patch --minutes 20 --size 1920x1080 --reload-every 60
python tools/soak.py --patch projects.umbra.patch --minutes 1 --size 320x180 --reload-every 5 --headless

# Which likely cause makes frames uneven, on a Mac: 5 minutes in one window, by itself (docs/mac-checks.md, 1)
python tools/pacing.py

# Gate 4: the stage checklist (docs/stage-checklist.md) against a running show. Samples stats.get every
# 10 s to .oblique/rehearsal/<time>/samples.csv and writes docs/gates/gate4.md. Manual items are asked
# only on a terminal; otherwise NOT RUN. --results FILE writes elsewhere
oblique ctl --list
python tools/rehearsal.py --session <PID> --minutes 60
```

## Architecture

Data flows unidirectionally: **Input → Processing → AV Module → Output**

### Core Components

- **`ObliquePatch`** (`oblique/core/oblique_patch.py`) – User-authored descriptor that wires inputs, processors, and modules together. It holds a `tick_callback(t: float) -> BaseAVModule` called every frame, or named scenes.
- **`ObliqueEngine`** (`oblique/core/oblique_engine.py`) – The live loop, for `oblique live`: creates the GLFW/OpenGL window, shows the runner's frames, manages audio playback on a background thread. `run(before_frame, after_frame)` takes per-frame hooks, and `stop()` ends it. With `fullscreen` it covers one monitor (`pick_monitor` in `oblique/core/monitors.py`); if that one is disconnected it goes on in a window and calls `on_status({"display": "lost", "monitor": name, "fullscreen": False})`. On macOS it runs `caffeinate` so the display stays on.
- **`FrameRunner`** (`oblique/core/runner.py`) – Draws one frame per `step()`, live and offline. See [Frame Runner](#frame-runner).
- **`BaseAVModule`** (`oblique/modules/core/base_av_module.py`) – Abstract base for all visual units. Subclasses implement `prepare_uniforms(t)` and declare `frag_shader_path`. The base class handles `TexturePass` dependency resolution, ping-pong buffering and calling `oblique.core.renderer.render_to_texture`.
- **`TexturePass`** – Declarative off-screen pass descriptor. Nest them in `prepare_uniforms` uniforms to build multi-pass pipelines; the framework resolves them depth-first each frame. Supports `inherit_parent_uniforms` (default `True`) to opt in/out of receiving parent uniforms.
- **`BaseProcessingOperator`** (`oblique/processing/base_processing_operator.py`) – Generic operator that reads from an audio input and produces a typed value. Subclasses implement `compute(frame)`; readers call `process()`, which computes once per frame and shares the result, so do not modify it. Overriding `process()` raises `TypeError`. Used as live shader parameters. Operators that read audio extend `HopOperator`; see [Writing Operators](#writing-operators).
- **`FrameContext`** (`oblique/core/frame.py`) – The frame being rendered. See [Frame Context](#frame-context).

### Frame Context

`FrameRunner.step()` opens a frame around tick and render. While it is open:

- `current_frame()` returns the `FrameContext`: `index`, `t`, `dt`, `fps`, `audio_time`, `seed`, `mode` (`"live"` or `"offline"`) and `audio_delay`. Outside a frame it raises `RuntimeError`.
- `rng()` returns a random generator seeded from the run's seed and the frame index. Each call in a frame yields the same numbers.
- Each operator computes once, and each module renders once per size and filter. A module used in two branches of a chain hands the same texture to both, and its ping-pong history advances once.
- Textures handed out stay valid until the frame ends.

Outside a frame, for example in a unit test, `process()` computes and `render_texture()` renders on every call. Only the runner calls `begin_frame(ctx)` and `end_frame()`. Frames do not nest.

### Frame Runner

`FrameRunner(patch, clock, source=None, store=None, seed=0, mode="live", *, ctx, size)` is the one place that ticks a patch (`tests/core/test_runner.py` checks this). A new way to run patches uses it and does not call `patch.tick()`.

- `step()` returns a `StepResult`: `texture` (the picture to show, the same as `runner.present`), `frame`, `error` and `stats` (`frame_ms`, `tick_ms`, `render_ms` of CPU time). Showing the picture and pacing are up to the caller, which calls `presented()` once the picture is on screen; `stats` then also carries `interval_p50_ms`, `interval_p99_ms` (last 600 frames) and `dropped` (intervals over 1.5 frame periods, since the start).
- The clock's `next()` returns `t` and `dt`: `OfflineClock(start, fps)`, `LiveClock()`, which counts from the first frame, or `AudioClock(playback.position)`. Live clocks limit `dt` to 0.1 s.
- `patch`, `clock`, `source` and `size` may be replaced between steps.
- **Live**, an exception in the tick or a render does not stop the loop. `present` keeps the last good picture (black before the first), `error` is an `ObliqueError` (`PATCH_TICK_FAILED`) with file and line, and it is logged once until a good frame has been drawn or the patch is replaced. **Offline** the `ObliqueError` is raised, with the original exception as its cause.

- **Standing still:** `hold(runner)` and `go_on(runner)` (`oblique/core/playback.py`, the method and action `pause`) stop the show in place.
  `step()` then returns the last frame, and draws only after `redraw()`, a few frames at the same `t` with `dt` 0. Setting a value, a
  new patch, a scene and `seek` ask for that themselves. Something else that should show in a stopped show calls `runner.redraw()`.

### Frame Pacing

`oblique live` waits for the display's refresh (vsync); `--fps` below the refresh rate is held by `FrameLimiter` (`oblique/core/pacing.py`), and `--no-vsync` paces by a timer alone. While a file plays, `t` is its playback position (`AudioClock`, fed by `AudioPlayback` in `oblique/core/playback.py`), so the picture does not drift from the sound; when the file ends, or no sound card opens, `t` goes on in real time. it logs the frame intervals when it ends, and `stats.get` has them. `core/runner.py` and `core/oblique_engine.py` do not sleep or read the wall clock (`tests/core/test_pacing.py`).

### Audio Latency

Live with a file, `audio_time` is what is coming out of the speakers (audio handed to the sound card less the output stream's latency) plus the A/V offset; with nothing playing it is `t` plus the offset. It never goes back, and may run ahead of playback or be below zero (silence). Live with a device, it is what has been captured; a negative offset delays it (`frame.audio_delay`), a positive one cannot look ahead, and `FrameStats.audio_lag_ms` estimates the lag.

The offset is in milliseconds, positive for a picture that reacts earlier. `oblique calibrate` stores it per sound output in `~/.config/oblique/config.toml` (`$XDG_CONFIG_HOME`), table `[av_offset_ms]` (`oblique/core/av_config.py`); `live` uses it, and `--av-offset-ms` replaces it for one run.

### Determinism

The same patch, audio and settings give the same frames. In the render path (`oblique/modules/`, `oblique/processing/`):

- Take time from `current_frame()` (`t`, `dt`) and random numbers from `rng()`. `tests/test_no_wallclock.py` fails on `time`, `datetime`, `random`, `uuid`, `os.urandom`, `glfw.get_time` and unseeded `np.random`. A module that draws random numbers in its constructor, where there is no frame, seeds them with a constant: `np.random.default_rng(7)`.
- State that advances by itself is scaled by `frame.dt`, never by a fixed step per call.
- Patches without feedback look the same at 30 and 60 fps at equal times. Feedback patches (a ping-pong pass: `FeedbackModule`, `UmbraModule`, `GrowthModule`) differ across frame rates by design, as each frame adds one step of history.
- `tests/test_determinism.py` renders every reference patch and Umbra twice. `tests/test_click.py` checks that `ref_click` flashes on the first frame after every click of `test:click120`. Analysis advances in 5.8 ms hops, so a frame less than about 11 ms after a sound may not see it yet.

`tools/gate1.sh` runs these checks and the video soundtrack tests, and prints a pass or fail line for each. It needs ffmpeg.

### Writing Operators

An operator that reads audio extends `HopOperator` (`oblique/processing/base_processing_operator.py`), so that its value is the same at 30, 60 and 120 fps.

- Set `self.audio_input` in the constructor and implement `step(window, hop_time)`, `value()` and `reset()`. Do not implement `compute()`, and do not read `peek()` or `read()`.
- Hop `k` ends at sample `k * hop` of `audio_input.timeline`. `step()` gets the `window` samples ending there, shaped `(window, channels)`, with zeros before time zero. `hop` is 256 and `window` 1024; both may be set per instance. Take the sample rate from the timeline.
- Each frame steps every hop up to `frame.audio_time`, never past the audio that has arrived. Outside a frame it steps up to the timeline's head. `value()` is what readers get.
- On the first call, a jump backwards or a gap over 2 seconds, `reset()` is called and the operator warms up on the last 2 seconds. State must live only in what `reset()` clears.
- A hop whose `step()` raises is not stepped again: the next compute goes on with the one after it.
- Give smoothing as a time, never as a factor per call. `retention(alpha, seconds)` converts a factor per step at 60 steps a second (time constant `-(1/60) / ln(1 - alpha)`).
- `Envelope` follows a `HopOperator` (or its `process` method) hop by hop. Any other callable it samples once per frame, so that case is not identical across frame rates.
- Use vectorised NumPy; no Python loop over samples.

Offline `audio_time` is `t`: the renderer advances the patch's `audio_output` to it before each frame, and a `HopOperator` advances its own input. Live, see [Audio Latency](#audio-latency).

### Scenes

A patch gives either a `tick_callback` or `scenes={"name": module_or_Scene}` with an optional
`initial=`. `Scene(module, preset=None, fade_s=None, pattern=None)` loads a preset on entry, morphed over the fade.
`oblique.go("name")` from patch code (a param function, say), `scene.go` over the control socket and
the `scene.go` action fade to another one; they call `runner.go(name, fade_s=1.0, curve="smooth")`.
A scene left for 30 s frees its history; a module that keeps pool targets between frames must forget
them in `release_history()`. `render`, `sheet` and `check` take `--scene NAME`.
See `projects/demo/demo_scenes.py`.

### Elektron Machines

`elektron(machine=None, names=None)` (`oblique/inputs/device/elektron/`) is an audio input whose channels have names:
`box["track 1"].hit`, `box["kick"]` with `names={"kick": "track 1"}`; `box` itself is the main mix. `machines.py` holds the
channels of every machine, from Elektron's manual; `tested` says whether one was heard on hardware. Without a name it
is whichever machine is plugged in. In a show it waits for the machine, offline it is silent without `--audio`.
`Hits(audio_input)` (`oblique/processing/hits.py`) finds the hits of a sound that is alone on its input.
`machine.list` on the control socket lists the channels of a running show. `machine.use` puts a machine in the place of
any patch's sound, as the page of `oblique path` offers when one is plugged in (`attached_inputs` in
`oblique/inputs/audio/attached.py` looks, through Core Audio). `play()` does not play a machine: it has outputs of its own.
See [docs/elektron.md](docs/elektron.md).

### Gear Clock

In `live`, `MidiClock` (`oblique/inputs/midi/core/midi_clock.py`) follows the MIDI clock, start, stop and
continue of one device, and the midi feature puts its `GearTime(beat, bpm, playing, synced)` on `runner.gear`, which each
frame carries as `frame.gear` (`None` offline and without a clock). Patches read it with `BeatClock`
(`oblique/processing/beat_clock.py`), which without gear counts at its own `bpm` from `t`. `Scene(module, pattern="A02")`
goes to that scene on program change 1; a mapping of the same program in `midi.json` comes first.
See [docs/elektron.md](docs/elektron.md) and `projects/demo/demo_clock.py`.

### Module Registry

Modules are registered via the `@oblique_module` decorator (`oblique/core/registry.py`). The decorator attaches metadata and enables discovery via `oblique list-modules` and `oblique describe`. An optional `example="..."` argument adds a short usage snippet to the catalogue.

```python
from oblique.core.registry import oblique_module

@oblique_module(
    category="audio_reactive",
    description="Dot-matrix FFT spectrum, coloured from cyan through white to orange by height.",
    tags=["audio-reactive", "frequency-split", "colorful", "rhythmic"],
    cost_hint="low",
    output="linear",
)
class SpectralVisualizerModule(BaseAVModule[SpectralVisualizerParams, SpectralVisualizerUniforms]):
    ...
```

`discover_modules()` walks the `oblique/modules/` package tree to find all decorated classes.

### Chain API

Modules can be composed fluently using `.to()` and `.mix()` on any `BaseAVModule`:

- **`.to(ModuleClass, **kwargs)`** – Pipes this module's output texture into the first `ParamTexture` / `BaseAVModule` field of the target module. `width` and `height` are inherited automatically. `name="grade"` names the new module in its [keys](#values-set-from-outside).
- **`.mix(other, amount=0.5, op=CompositeOp.SCREEN)`** – Blends this module with another via `CompositeModule`. Returns a `BaseAVModule`, so chains can continue.
- **`.finish(**grade)`** – Ends a chain: `.to(BloomModule).to(GradeModule, **grade)`. Modules pass linear light to each other and this makes the picture ([docs/colour.md](docs/colour.md)).

<!-- runnable -->
```python
from oblique.core.oblique_patch import ObliquePatch
from oblique.modules.composition.composite_module import CompositeOp
from oblique.modules.core.visual_noise import VisualNoiseModule, VisualNoiseParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.modules.effects.level_module import LevelModule
from oblique.modules.generative.calabi_yau import CalabiYau, CalabiYauParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    source = VisualNoiseModule(VisualNoiseParams(width=width, height=height))
    background = CalabiYau(CalabiYauParams(width=width, height=height))
    result = (
        source
        .to(BlurModule, kernel_size=5)
        .to(LevelModule, brightness=0.1)
        .mix(background, amount=0.5, op=CompositeOp.ADD)
        .to(FeedbackModule, feedback_strength=0.9)
    )

    def tick(t: float):
        return result

    return ObliquePatch(tick_callback=tick)
```

Prefer `.to()` / `.mix()` over manually constructing nested params.

### Building Blocks

[docs/blocks.md](docs/blocks.md) lists the modules and helpers learnt from the patches, and what each is for;
`projects/studies/` shows them at work. For code that uses or adds to them:

- **`self.phase("speed", t)`** is a module's clock for something that moves at the speed in that field. It goes
  on when the speed changes; `t * speed` would jump.
- **`Score(features)`**, `Ease`, `ramp`, `breath`, `smooth` (`from oblique import ...`, code in `processing/score.py`
  and `processing/motion.py`): drops and breaks, the age of each hit, and gliding values.
- **Many quads in one pass:** `TexturePass.instances = n` draws `n` quads, placed by a vertex shader, the `.vert` file
  of the same name beside the `.frag`. Their light adds up, or with `brightest=True` the strongest shows. See
  `modules/generative/strokes.py`.
- **`CompositeOp.LIGHT`** sums two lights whatever their alpha. `ADD` weighs the top by its alpha.
- Positions are frame heights from the middle, right and up (`center`, `look_at`, `place`, `lamp`). Widths in `_px` are
  pixels of a frame 900 high.

### Toolkit

Every capability is one typed function in `oblique/toolkit/`, and the command line is built from the table of those functions (`oblique/toolkit/registry.py`). `cli.py` only parses, calls and prints.

```python
from oblique.toolkit import render_frame, session

with session():  # one GL context and its compiled shaders for every call inside
    result = render_frame(patch="projects.umbra.patch", t=5.0, audio="test:groove")
result.path, result.metrics, result.to_dict()
```

- A tool called outside `session()` opens its own. Between calls in a session, edits to the patch file, its shaders and their includes are picked up, and a broken shader is an error rather than the last good version.
- `--json` prints `{"ok": true, "result": {...}, "warnings": [...]}`, where `result` is the function's `to_dict()`, or `{"ok": false, "error": {...}}`.
- Calls over MCP have limits (`LIMITS`, `check_limits` in `registry.py`, `time_limit.py`; [docs/mcp.md](docs/mcp.md#limits)). A tool that keeps frames in memory says how many with `@tool(..., holds=...)`.
- To add a tool, add one file to `oblique/toolkit/`:

```python
@dataclass
class SheetResult(Result):
    path: ImagePath  # an image the caller may want to see

    def summary(self) -> str:  # printed without --json
        return f"Wrote {self.path}"


@tool("contact_sheet", "Render a patch over time into one image.", cli="sheet")
def contact_sheet(*, patch: str, width: int = 480, height: int = 270, columns: int = 6) -> SheetResult:
    """Longer explanation.

    Args:
        columns: Cells in a row.
    """
    with open_renderer(patch, width=width, height=height) as renderer:
        ...
```

Parameters are keyword-only and hinted; `patch`, `width`, `height`, `fps`, `audio`, `seed`, `set`, `params` and `out_dir` have shared documentation, and every other one needs an `Args:` entry. A tool that renders takes `set: dict[str, float] | None = None` and `params: str | None = None` and passes both to `open_renderer()`, which applies them. Import graphics libraries inside the function, never at the top of the file. Add an example call to `EXAMPLES` in `tests/toolkit/test_toolkit_tools.py`.

### Headless Renderer

`oblique/core/headless_renderer.py` provides GPU rendering without a window (EGL/osmesa context). Used by `oblique render` for single frames, PNG sequences, and video export. `--inspect` prints frame analysis stats without saving, plus `audio_rms` and `audio_peak` of the 50 ms before `t` (`null` without audio).

`render_video(start_t, end_t, fps, output_path, sound=True, run_up=0.0)` writes `.mp4`/`.mov` with H.264 (`-crf 16`, yuv420p) and, unless `sound=False` (`--no-audio`), AAC sound: the patch's `audio_output` from `start_t` for the length of the video, zeros past the end of the audio, no audio track without an `audio_output`. Sound is read from the in-memory data, so it does not depend on the head. The file goes to `<output>.partial` and is renamed only on success; any failure, including one raised by the patch, deletes the partial and leaves an old file alone. Odd sizes round down to even with a warning (a factory is rebuilt at the even size; a patch instance is cropped). Missing ffmpeg exits 10 before anything is written. GIF is silent and needs no ffmpeg. `run_up` renders seconds before `start_t` without writing them.

`HeadlessRenderer(patch, width, height, audio="patch", warmup=2.0, seed=0)` takes a patch or its factory. Tools reach it through `open_renderer()` in `oblique/toolkit/session.py`. The audio moves with the picture.

- **Sequence or video:** frame `i` is at `t = start + i / fps`, with no run-up. The frame count is `frame_count(duration, fps)` from `oblique.core.frame`.
- **Single frame at `t`** (`--t`, `render_to_file`, `render_single`, `inspect`): the last frame of a run at 30 fps over the `warmup` seconds before `t` (`--warmup 0` turns it off), so it equals that frame of a sequence.
- With a factory, every single frame and sequence starts from a newly built patch. A patch instance keeps its state, such as feedback trails.
- `render_frame(t)` is the raw primitive: the next frame, with no run-up. `step(t)` is the same without reading the pixels back, and returns the runner's `StepResult`.
- `--audio` (`audio=`) replaces the patch's audio inputs with `test:<name>` or a file, and needs a factory. A live device cannot be rendered offline.

### Frame Analysis

`oblique/core/frame_analysis.py` provides diagnostic metrics for rendered frames:

- **`analyze_frame(arr)`** – Returns brightness (`max_value` is the brightest channel of any pixel, 0 to 1), color, saturation, edge density, spatial balance, and boolean flags (`is_blank`, `is_saturated`, `is_dark`, `has_color`).
- **`analyze_temporal(frames)`** – Motion metrics across a sequence (`mean_motion`, `is_static`, `is_chaotic`).
- **`perceptual_hash(arr)`** / **`hash_distance(h1, h2)`** – Bitstring hashing for frame similarity.

### Errors

A failure an author can cause is an `ObliqueError(code, message, hint, file, line, details)` (`oblique/core/errors.py`); `CliError` is a subclass. The code decides the exit code: `PATCH_*` (except `PATCH_NOT_FOUND`), `SHADER_*` and `UNIFORM_*` exit 60; `MEDIA_NOT_FOUND` and `EXPORT_FAILED` 40; `AUDIO_DEVICE_NOT_FOUND` 20; `GL_CONTEXT_UNAVAILABLE` 30; `FFMPEG_MISSING` 10; `PATCH_NOT_FOUND`, `PARAM_*`, `MODULE_UNKNOWN` and `AUDIO_SOURCE_INVALID` 2; `INTERNAL` 50. Codes may be added, never renamed.

The CLI prints `error[CODE]: message`, `at file:line` and `hint:` on standard error. With `--json` it prints `{"ok": false, "error": {...}}` on standard output, and everything that is not the command's result goes to standard error.

Load patches with `load_patch(ref, width, height)` from `oblique.core.patch_loader`. It returns a `LoadedPatch(patch, module, ref, file)`. A `.py` file is executed again on every call; call `unload_patch(ref)` to re-read a module. A missing media or audio file raises `MEDIA_NOT_FOUND`.

### Module Parameters

Module params are typed dataclasses extending `BaseAVParams` (which requires `width` and `height`). Parameters can be static values, callables, or `BaseProcessingOperator` instances.

Declare a number with its range, and read it in `prepare_uniforms` with `self.value("radius")`, never as `self.params.radius`: `value()` calls a function or operator and applies what was set from outside. A two-number field gives a tuple.

```python
from oblique import param

@dataclass
class GlowParams(BaseAVParams):
    input_texture: ParamTexture
    radius: ParamFloat = param(8.0, min=0.0, max=64.0, unit="px", doc="Reach of the glow.")
```

A value of a kind that the field's hint does not allow is refused as the patch loads (`PATCH_VALUE_KIND`, `wrong_kinds()` in
`oblique/core/params.py`), in every scene. So hint each field with all that it takes. What a function returns is not checked.

Without a declared range it is 0 to `max(1, 2 * default)`. `_resolve_param()` still resolves lists and strings, and `_resolve_resolution()` the size.

### Values Set from Outside

Every numeric field of every module in a patch has a key, `<module name>.<field>`, that `--set`, `--params`, the control socket and MIDI use. `oblique params <patch>` lists them. The code is in `oblique/core/param_store.py`.

- **Path of a module:** the patch's file, `#` and the module's name (`projects/studies/skin.py#bone`): what `c` copies on the page of
  `oblique path`. `module.made_at` has the lines of the patch that build it (`core/building.py`).
- **Module name:** the `name` param (`LevelParams(name="grade", ...)`, `.to(LevelModule, name="grade")`, `.mix(other, name="blend")`), or the class name in snake case without `Module`. A name already taken gets `_2`, `_3` and so on, in creation order. Name modules whose keys matter.
- **Field:** a two-number field has `.x` and `.y` keys. Booleans are 0 or 1. Strings, enums, lists, textures, `width` and `height` have none.
- **Fixed value:** the set value replaces it, also if the patch writes it in every tick.
- **Bound value** (a function or operator): it keeps following its source, multiplied by the set value, which goes from 0 to 2. `oblique params` shows it as `scales`, and `--json` as `"bound": true`.
- **Past the range:** a range is how far a dial turns. `store.widen(key, to)` (`params.widen`, and the page) takes a value past it until
  `store.clear(key)`; counts and switches stay inside (`entry.widens`). `set()` clamps, so what puts back values that were set before, such
  as a preset or a take, calls `store.make_room(values)` first. `--set` beyond a range is an error.
- `PARAM_UNKNOWN` names the three closest keys, and `PARAM_OUT_OF_RANGE` the range.
- `controls(module, group=None)` marks a module's values as worth showing, with the heading `group` (`shown` and `group` in `params.list`). It does not change the module, and keys do not depend on it.

A `ParamStore` belongs to one run. Modules register with `active_store()` when they are built. Build a patch inside `with store.rebuild():` (`keep=False` to undo it afterwards in any case), which makes the store active, gives names out afresh, keeps the values that were set, and restores the old state if the block raises. Then call `store.apply(values)`, which raises for a bad key or number; `store.set()` clamps instead, and `store.clear(key)` gives a value back to the patch. Modules built while a frame is drawn get no keys, so build them in the patch factory.

### Presets

`oblique/core/presets.py` reads and writes them ([file format](docs/control-protocol.md#presets)).
`load_preset(patch_file, name, store, ramps=None, morph_s=0.0)` sets a preset's values and returns the
keys the patch lacks; with `ramps` (`oblique.control.ramps.Ramps` of the same store) it morphs over patch
time. `open_renderer(..., preset=name)` does it offline, before `set` and `params`, so a tool that renders
takes `preset: str | None = None` and passes it on. The action `preset.load` takes `name` and `morph_s`.

### Shader System

- Shaders live alongside their module in `oblique/modules/<category>/shaders/` or in `oblique/shaders/` for shared snippets.
- A relative shader path such as `modules/effects/shaders/feedback.frag` is resolved from the `oblique/` package directory.
- The preprocessor (`oblique/core/shader_preprocessor.py`) resolves `#include "path"` and `#include <lygia/...>` directives before compilation. `preprocess_shader(path)` returns `PreprocessedShader(source, line_map, files)`; compile errors (`SHADER_COMPILE`) are mapped through `line_map` to the file and line that hold the mistake, and a missing include is `SHADER_INCLUDE_MISSING`.
- All shaders must start with `#version 330 core`.
- GLSL uniform names must match the keys returned by `prepare_uniforms`. All uniform keys must use the explicit `u_` prefix.
- `u_resolution` is injected automatically.

### Shader Error Recovery

A compiled shader is kept with the stamps of the files it was made from (`_shader_cache` in `oblique/core/renderer.py`), and drawing never looks at the files again. With hot reload on, `recompile_changed_shaders()` compiles again only the shaders that include a changed file. One that fails (it does not compile, or an include is missing) keeps its last good program, is reported once with the mapped file and line, and is tried again only when one of its files changes. A shader that never compiled raises its error in every frame that draws with it.

### Hot Reload

`oblique/core/reload.py`: `Reloader(runner, loaded_patch, roots)` keeps a running patch up to date with its files, and changes nothing if the edit is broken. A thread only polls file times, four times a second. `poll()`, called by the live loop before each frame, does the work on the render thread, and `request()` forces a reload.

- **Watched:** the patch file, every imported Python file under `roots` (`default_roots()`: where the patch's imports start, and the working directory; never installed packages or `oblique/` itself), and every file of every shader in use.
- **Python edit:** a `Candidate` loads the patch, draws two frames of it off screen at a quarter of the width and height, then loads it once more and swaps that copy in. An error at any point leaves the old patch, its imported modules, the stored values, the inputs and the MIDI map as they were. That includes the swap itself. Once the new patch is shown, a `midi_map()` or `midi_learn()` call it made, or a listener, that fails is only logged. A factory therefore runs twice per reload, so it must not have side effects beyond building.
- **Inputs:** an audio or MIDI input constructed with the same arguments as a running one is the running one (`oblique/core/building.py`), so the sound is not interrupted. Other audio replaces it and starts from its beginning. Inputs the new patch does not build are stopped.
- **What carries over:** set values by key, and ping-pong targets by module name, class, pass name, size, format and filter. State that a module keeps in Python attributes starts afresh; audio operators warm up on the last 2 seconds.
- **Events:** `reload_started`, `reload_ok` (seconds) and `reload_failed` (error) are logged and passed to `on_event`.

### Render Targets

`core/targets.py` provides a `TargetPool`, one per GL context, installed by `set_ctx` and reached with `target_pool()`. A `Target` is a texture and its framebuffer, made once and reused, so a warmed-up frame creates no GPU objects.

- **Transient** targets hold the output of an ordinary pass. They return to a free list when the frame ends, so a texture from `render_texture` is valid until then.
- **Persistent** targets hold ping-pong history. They are keyed by the module's `uid` and released when the module is garbage collected or through `release_owner(uid)`. `move_owner(old, new)` hands them on.
- **Images** that a module uploads go through `upload(uid, ...)`, which releases them with the module's targets.
- `scratch()` is a block for frames that are only tried: what is made inside it is released at its end.
- `create()` makes a target that its holder frees with `release()`, such as the runner's `present`.
- Free targets unused for 600 frames are released. `cleanup_texture_cache()` releases everything except targets from `create()`.
- **Format**: `rgba16f` by default. A module's class attribute `texture_format` (`rgba8`, `rgba16f` or `rgba32f`) applies to all its passes, and `TexturePass(format=...)` overrides it. A pass that stores state rather than colour, such as particle positions, needs `rgba32f`. Read a texture back with `read_pixels(texture)`, which returns float32 for any format.

### Profiler

`oblique profile <patch>` (tool `profile`) lists a patch's passes by GPU time, with the CPU time of `tick`, `uniforms`, `audio` and `present`. A `FrameRunner` has the same measurements in `runner.profiler`: `enable()`, step, then `snapshot()` (plain JSON data). It is off by default and then issues no queries.

- A pass is named by its module (`bloom_grade`; class name in snake case without `Module`, `_2` for a second instance) and its pass name: `main` for a module's own shader unless it sets `self.texture_pass.name`, a `TexturePass`'s `name`, or else the uniform it is bound to (`u_outer/u_inner` when nested). Passes of one module that would share a name get `_2`. `engine` / `present` is the runner's copy of the picture.
- CPU sections exclude what runs inside them, so audio analysis asked for by a tick or `prepare_uniforms` counts as `audio` only.
- GPU time comes from timer queries read four frames later. On software renderers, whose queries do not count the drawing, and where queries are refused, each pass is timed between `ctx.finish()` calls.

### Light Path

`oblique light-path` draws a patch as the pictures of its modules. `PathReader` (`oblique/core/light_path.py`)
reads it while the patch draws: `watched_by(watcher)` in `base_av_module.py` reports each module's texture and each
param that is worked out, and `reporting_reads(tell)` in `oblique/core/listening.py` each feature of the sound that is
read. A new musical signal of `AudioFeatures` or `Score` is declared with `@heard` instead of `@property`, so that
it is named there. `light_path_layout.py` folds large patches
and places the steps, for the picture (`light_path_picture.py`) and for the page. Nobody watches a
running show, and watching does not change the frames.

`LivePath` (`oblique/core/live_path.py`) reads a running patch, as `runner.observer`, a context around each live
frame. It draws the pictures small into a few sheets inside the frame and picks up the copies before the next one.
`control/features/path.py` packs them on threads and publishes `path.frame`, only while a client wants it.

Each frame also carries the inputs: the sound (`core/inputs_view.py`), the features that were read, with their values
from `reporting_reads`, and `MidiMapper.controls()`.

`oblique path` is the page, in `oblique/path_ui/`. It runs in a process of its own, `LiveShow`, a client of the
control socket. `play_patch` plays a patch without a window and opens it. `PathServer` answers on other threads, only on
127.0.0.1, under a secret in the address, and refuses other hosts and sites: keep `_inside` in front of every
answer. The page is plain HTML, CSS and JavaScript without a build, sets names and messages as text only, and uses
violet for what the sound moves and nothing else. Its keys are few and all in `ACTIONS` in `page.js`, from which the
hints on buttons and the `?` list are drawn: plain keys play and change the patch, `⌘` is for the app (`⌘,`, `⌘[`, `⌘Z`).
Oblique.app adds no bar of its own. The page asks it for its menus and Back by `app.postMessage`, and it answers through `window.oblique`.
The list that opens a patch (`open.html`, `⌘P`) is a page of its own that the app lays over the window, as it is needed
without a show too. So is its home screen (`home.html`), which a fresh install starts on, and behind which a show stands still. `stills.py` keeps the pictures in it. The chosen module or input is in the address, so Back works.

The page is a map. `lay_across` places the nodes on a plane, and `lay_out` does where the window is narrow; `page.js`
moves a camera over it (`look`, `putAll`) and keeps names and lines the same size at any distance. The panel is there
only while something is chosen. A stack opens on the map, in its own place. A dial sets a value of the running show
(`POST set`, `params.set`), never of the patch's files. The panel is `--panel` wide, which its edge drags; `remembered.py` keeps that, and the resolution and MIDI inputs chosen in the settings. While `state.teaching` is set, a click on a dial, a preset or the
blackout maps the next MIDI control that moves to it (`midi.learn`).

### Debug Mode

Enable with `--debug` on `live` or `render` commands, or call `set_debug_mode(True)` from `oblique.core.renderer`. When active, the renderer reports:
- Extra uniforms provided by Python but not consumed by the shader
- Missing uniforms expected by the shader but not provided by Python

Each is a `UNIFORM_EXTRA` or `UNIFORM_MISSING` warning with the module class and shader file. `collect_warnings()` from `oblique.core.errors` gathers them.

### Creating a New Module

1. Create `oblique/modules/<category>/my_module.py` with a `MyParams(BaseAVParams)` dataclass, whose numbers are declared with `param()`, and a `MyModule(BaseAVModule[MyParams, MyUniforms])` class.
2. Decorate the class with `@oblique_module(category=..., description=..., tags=[...], cost_hint=...)`.
3. Implement `prepare_uniforms(self, t: float) -> MyUniforms` returning a dict of uniform values (numbers through `self.value("...")`, all keys must use the `u_` prefix).
4. Set `frag_shader_path` as a class attribute pointing to the `.frag` file.
5. Create the GLSL shader at `oblique/modules/<category>/shaders/my_module.frag`.
6. Ensure the module works with the chain API — include a `ParamTexture` / `BaseAVModule` field in your params if the module accepts a texture input.

See `oblique/modules/audio_reactive/spectral_visualizer.py` as a minimal reference.

### Control Socket

Every `live` opens a Unix socket at `~/.oblique/run/<pid>.sock` (`--no-control`: none) that speaks JSON lines. [docs/control-protocol.md](docs/control-protocol.md) describes every method and event; `oblique ctl` and `ControlClient` (`oblique/control/client.py`) are its clients. Code in `oblique/control/`:

- **`show.py`** — `Show`, the shared work around the frames of `live`: values, loading, `Reloader`, `ControlServer` and hooks. Before each frame it calls `server.pump()`, then `reloader.poll()`, then the hooks of `show.on_frame(hook)`, which get `dt`.
- **`features/`** — one file per feature with `install(show)`, found by itself. Add methods with `show.server.register(method, handler)` and describe them in the protocol document (a test compares the names).
- **`server.py`** — `ControlServer(runner, store, reloader=None)`. Handlers run on the render thread between frames with the request's `params` as keyword arguments, return JSON-ready data and raise `ObliqueError`; `server.defer(work, *args)` runs slow work on a thread, and its future may be returned. `server.publish(event, data)` and `server.set_status(name, value)` work from any thread; event names are in `protocol.EVENTS`. `server.call(method, **params)` calls a method in-process. The loop never waits for a client.
- **Roles** — a connection may only watch until `hello` shows a key from `<pid>.artist` or `<pid>.agent` beside the socket. `protocol.may_call(role, method)` has the lists, and a new method is the artist's until it is added to one. `ControlClient.connect(role=...)` shows the key.
- **`actions.py`** — `register_action(name, fn)`, `run_action(name, **kw)`: what a MIDI note can trigger. A feature registers a closure over `show` in its `install`.
- **`features/midi.py`** — opens the inputs (`MidiPorts`, `oblique/inputs/midi/core/midi_ports.py`, the only place that opens and reads them) and feeds `MidiMapper` (`oblique/core/midi_mapper.py`): mappings, pickup, 30 ms slew, learn and `midi.json`. `midi_map(cc, key)` in a patch is a default that the file overrides.
- **`features/studio.py`** and **`features/transport.py`** — notes, takes and options; `seek` and loops. The files are `oblique/core/sketchbook.py`, `playback.seek(runner, t)` moves in the track.
- **`ramps.py`** — `server.ramps.start({key: target}, seconds)` moves values over patch time.
- **`sessions.py`** — `live_sessions()`, `find_session()`, `wait_for_session(process)`.

`python -m oblique.testing.headless_show <patch> --size 320x180 --seconds 120` is such a show without a window or sound, for containers and tests.

### Live

`oblique live` is `launch()` in `oblique/launch.py`: a [`Show`](#control-socket) in an `ObliqueEngine` window, with the
log in the terminal. It reloads shaders and Python when files change (`--no-hot-reload-*` turns that off), and without a
patch it opens the sandbox `.oblique/repl_patch.py`. `oblique start` is an alias, kept for programs that call it.
There is no control surface in the terminal: controls are clients of the [control socket](#control-socket).

### Swap and Drop

`oblique/core/edits.py` swaps or drops modules of a patch that its factory has just built: `load_patch(..., edits=)` calls
`apply_edits`. `Reloader.edit(edits)` shows the running patch with other edits by the way of a reload, so they are tried off
screen, and every later reload makes them again. If the code no longer works with them, it is shown without them and
`Reloader.outcomes` says why. `control/features/edit.py` has the `edit.*` methods with undo, and keeps the edits in the
sketchbook (`edits.json`, and in takes). Its one saved state (`save_state`, `reload_state`) is in memory only. Nothing writes them into the patch's code but an agent, by
[these rules](docs/building-together.md#writing-the-artists-swaps-and-drops-into-the-code).
`swaps_for(module)` says what fits. A module class whose defaults show nothing gets values in `PREVIEW_VALUES`
(`oblique/core/catalog.py`), which a swap starts from too.

### Blackout, Freeze and Panic

`runner.stage` (`oblique/core/output_stage.py`) sits between `runner.present` and the screen:
`StepResult.texture` is `present` times `master.level` times the blackout, `present` itself (and so
`frame.grab`) is not dimmed, and a freeze stops updates to it while the patch runs on.
`runner.panic()` also clears every persistent target and calls `runner.to_initial_scene`. A running
show has the methods and actions `blackout`, `freeze` and `panic`; in the output window
(`oblique/core/window_keys.py`) the keys are `b`, `f` and `ctrl+p`, and Escape does
nothing to the output. Black itself needs no shader: if `output.frag` fails, a blackout is black at
once, without its fade, and `master.level` between 0 and 1 is not applied (offline the error is raised).

### AudioFeatures

`AudioFeatures(audio_input, num_bands=64)` (`from oblique import AudioFeatures`) is the standard
set of musical signals: `kick`, `hat`, `kick_count`, `hat_count`, `kick_times`, `hat_times`,
`kick_age`, `bass`, `mid`, `high`, `energy`, `spectrum`, `groove`, `tempo_bpm`, `beat_phase` and
`section`. The class docstring gives each one's meaning.

It is a `HopOperator`: read an attribute, or pass `features.bind("kick")` as a module value.
There is nothing to call each frame (`update(t)` is a no-op that warns once). Values are the same
at any frame rate. After the first read, a jump backwards or a gap over 2 seconds, it rebuilds
from the last 2 seconds, so counts, tempo and `section` restart from what was heard there.
Beats come from kicks only: with no kick drum, `tempo_bpm` stays 0.

`testsignals.groove_kick_times()` is the ground truth for the kicks of `test:groove`.

### Inputs

All inputs extend `BaseInput` (`oblique/inputs/base_input.py`) with `start()`, `stop()`, `read()`, `peek()`.

- **`AudioFileInput`** (`oblique.inputs.audio.core.audio_file_input`) – Reads WAV/FLAC/AIFF/OGG files. Constructor: `AudioFileInput(file_path, chunk_size=1024)`.
- **`AudioDeviceInput`** (`oblique.inputs.audio.core.audio_device_input`) – Captures from a live audio device. Constructor: `AudioDeviceInput(device_id=None, channels=None, samplerate=44100, chunk_size=256)`. Use `audio_device_like("Digitakt")` for fuzzy name matching.

Both read from an **audio source** (`oblique/inputs/audio/sources.py`) that owns an **`AudioTimeline`** (`oblique/inputs/audio/timeline.py`): `input.timeline.read_window(end_time, n)` and `read_between(start, end)` return `(n, channels)` float32. Reads before time zero or past `head_time` are zeros. `head_time` follows what has been played (files) or captured (devices, last 30 s). Offline, `input.advance_to(t)` moves it, forwards or back.

Audio source strings, for `open_source(spec)` and overrides:

| String | Meaning |
|---|---|
| `patch` | Whatever the patch itself opens (the default) |
| `test:groove`, `test:phrases`, `test:click120`, `test:silence`, `test:sweep` | Synthesised test signals |
| a file path | Any WAV, FLAC, AIFF or OGG file |
| `device:<name>` | A live device, matched like `audio_device_like` (live modes only) |

`with oblique.inputs.audio.override(spec):` (or `set_audio_override(spec)`) makes every `AudioFileInput`, `AudioDeviceInput` and `audio_device_like` built inside use that source, so a patch that opens a sound card runs without one. They share one source and so one clock; requested channel `i` maps to source channel `i % n`.
- **Device recovery** – In `live` a sound or MIDI device that goes away, or is not there
  at the start, is looked for by name once a second; meanwhile analysis hears silence and
  `status.audio` / `status.midi` say `lost`. `--audio-required` makes a missing sound device an error.
  PortAudio is only opened and listed under `oblique.inputs.audio.devices.lock`.
- **`MidiInput`** (`oblique.inputs.midi.core.midi_input`) – Real-time MIDI via `mido`, buffers note/CC events, tracks transport state.

### Code Conventions

- PEP 8, lines ≤ 100 characters (ruff configured in `pyproject.toml`).
- Strong typing throughout; use dataclasses for all parameter objects.
- Prefer absolute imports (`from oblique.core...`).
- Prefer `.to()` / `.mix()` over nested module constructors.
- Prefer adding new modules over modifying the core engine.
- Patch factory functions (default name `oblique_patch`) always have signature `(width: int, height: int) -> ObliquePatch` — `live` passes the window size times `--pixel-density` (default 1; `auto` is 2 on Retina) times `--render-scale` (default 1.0).
- Targets macOS / Apple Silicon (Linux renders headless for development and CI); GLSL 330 required.
- Target 60 FPS at 1080p; avoid blocking CPU calls and large CPU↔GPU transfers.

### New Module Checklist

- [ ] `@oblique_module` decorator with `category`, `description`, `tags`, `cost_hint`
- [ ] `Params` dataclass extending `BaseAVParams`, numbers declared with `param()` and read with `self.value()`
- [ ] `prepare_uniforms(t)` returning typed dict (all keys with `u_` prefix)
- [ ] `frag_shader_path` class attribute
- [ ] GLSL shader in `oblique/modules/<category>/shaders/`
- [ ] `ParamTexture` field if module accepts texture input (chain API compatibility)
- [ ] `output="linear"` or `"display"` in the decorator ([docs/colour.md](docs/colour.md)); end patches with `.finish()`
- [ ] A test calls `assert_module_bar(build)` from `tests/module_bar.py`: not blank, uniforms match, same at any size
