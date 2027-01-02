# How to work on an Oblique patch: a guide for agents

A patch is a Python file that wires visual modules to music. You work on one by editing that file
and looking at what it renders.

**The artist directs.** [building-together.md](building-together.md) is how the two of you work: they decide
what the patch becomes, and you offer, build and show, one step at a time. This guide is the other half: the
tools, how patches work, and the things that are easy to get wrong.

Three places to take material from:

- The patch as it is. Swapping one module or adding one on top beats starting over.
- The [building blocks](blocks.md). They give form, material, light, depth, travelling hits and composition.
- The [cookbook](cookbook/index.md): twelve small patches with a picture of each, to start a new patch from.

## Two ways to use the tools

With a shell, run the commands from the repository root. Over MCP (see [mcp.md](mcp.md)), call the
tool of the same job; you edit the patch with your client's own file editor. The guide shows the
shell form and names the tool.

| Job | Command | MCP tool |
| --- | --- | --- |
| Find a module | `oblique list-modules` | `list_modules` |
| Read a module's inputs and ranges | `oblique describe FeedbackModule` | `describe_module` (`module_name`) |
| Look up a path the artist pasted | `oblique describe projects/my_patch/patch.py#grade` | `describe_module` (`module_name`) |
| Start a patch | `oblique new patch my_patch --template audio` | `scaffold` (`kind="patch"`, `name`, `template`) |
| Is it sound? | `oblique check projects.my_patch.patch` | `check_patch` |
| See it over the music | `oblique sheet projects.my_patch.patch` | `contact_sheet` |
| See what each module adds, to find the one to change | `oblique light-path projects.my_patch.patch --t 12` | `light_path` |
| Look closely, and find faults | `oblique critique projects.my_patch.patch` | `critique` |
| See one moment, or a clip | `oblique render projects.my_patch.patch --t 12` | `render_frame`, `render_video` |
| See what can be tweaked | `oblique params projects.my_patch.patch` | `list_params` |
| Before and after | `oblique compare` (two patches) | `compare` (`a`, `b`) |
| What was tried, said and chosen | `oblique sketchbook projects.my_patch.patch` | `sketchbook`, `note` |
| Keep a version, go back to one | `oblique take`, `oblique take-restore` | `take_save`, `take_restore` |
| Several options, side by side | `oblique variations` | `variations` (`options`) |
| Where the time goes | `oblique profile`, `oblique bench` | `profile`, `bench` |
| Watch a running show | `oblique ctl --as watch` | `live_sessions`, `live_get_params`, `live_grab_frame`, `live_watch`, `live_stats` |
| Name the tracks of an Elektron machine | `oblique list-machines` | `list_machines`, `live_machines` (in a running show) |

A running show may be a performance. Look as much as you like, but change one (`live_set_param` and
the other write tools) only when the person opened it to you with `--with-agent`, or asked you to.
In a shell, call `oblique ctl --as agent`: without `--as` it acts as the artist, which you are not. See [mcp.md](mcp.md#running-shows).

`--json` prints any result as one JSON object; MCP returns the same as `structuredContent`, plus the
pictures. Options are tool arguments with `_` for `-`: `--cell-width` is `cell_width`,
`--set k=v` is `set: {"k": v}`, a repeated `--bursts` is a list.

A patch is named `projects.my_patch.patch` (run from the repository root) or by the path of its
`.py` file. Add `:function` if the factory is not called `oblique_patch`.
Pictures go to `.oblique/out/` unless you give `--out-dir`; the path is printed.

## One change

Between two things the artist sees, this is the work. Keep it small: they should be looking at something new
within minutes.

1. **Know what is wanted.** Say in a sentence what you will change and what it should do for the picture. If they
   named an artist or a work, take the quality that is meant (pace, density, light) and work from that. Do
   not rebuild the work.
2. **Find the module.** A path such as `projects/my_patch/patch.py#grade`, copied from the light path in the browser, names
   one module: `oblique describe` with it gives the line that makes it, what feeds it and its keys. Otherwise
   `oblique light-path projects.my_patch.patch --t 12` shows what each module of the patch
   adds. [catalog/index.md](catalog/index.md) has a picture of every module there is (MCP: resource
   `oblique://catalog`, and `describe_module` returns the picture). `oblique describe CalabiYau` gives inputs and ranges.
   It does not name the params class: that is the class name, less a final `Module`, plus `Params`
   (`BlurModule` takes `BlurParams`). The exception is `GridSwapModuleParams`.
   Do not run `oblique catalog` to browse: it rewrites `docs/catalog/`.
3. **Try values first.** `--set` changes numbers without editing (keys from `oblique params`), and
   `oblique variations` puts several options side by side.
4. **Edit** `patch.py`: swap a module, add one, or write down the values that were chosen. One thing at a
   time, so that it is clear what did it. There is no patch yet? `oblique new patch my_patch --template audio`
   (templates: `basic`, `audio`, `elektron`, `feedback`), or copy a recipe's folder from `projects/cookbook/` to
   `projects/my_patch/`. Existing files are never overwritten by `new`. Leave `projects/personal/` alone:
   it holds one artist's own pieces, not examples.
5. **Check:** In a running show the reload is the check, so go on to the next step; the rest of this one waits until
   the artist keeps the change ([the fast loop](building-together.md#the-fast-loop)). Without a show, run
   `oblique check projects.my_patch.patch --duration 24` and fix errors first. By default `check` covers
   only the first 4 seconds, which in `test:groove` is a quiet intro.
6. **Look at it yourself** before you show it. In a running show, `live_watch`; else
   `oblique sheet projects.my_patch.patch --start 8 --duration 4`. A passing check does not mean that the picture is
   good. `oblique critique projects.my_patch.patch` gives larger bursts and measures faults, such as clipping, lifted
   blacks and flashing ([what each one means](look/README.md)). A failed one is a question to answer, not always a fault.
7. **Show it and ask.** Put it beside what was there before (see [Comparing](#comparing)), and let the artist choose.
   You give no score, and you do not decide that the patch is finished.

When nobody is there to answer, stop at a first version or a few options that are ready to look at, and say what you
want to know. Do not go on alone to a finished patch.

## A patch

A quiet scene, a drop scene and a finishing step for each.

<!-- runnable -->
```python
from oblique import AudioFeatures, AudioFileInput, ObliquePatch
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.effects.displace import DisplaceModule
from oblique.modules.effects.palette import PaletteModule
from oblique.modules.generative.shapes import ShapesModule, ShapesParams


def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))
    f = AudioFeatures(audio)

    # No beat: a few long threads, slowly bent. They swell with the music.
    threads = ShapesModule(
        ShapesParams(width=width, height=height, name="threads", shape="line", count=9, radius=1.0, spread=0.05)
    )
    calm = threads.to(DisplaceModule, name="bend", amount=lambda: 0.05 + 0.2 * f.energy, scale=1.2, speed=0.1)
    # Beat: nested squares, wound tighter and drawn thicker on each kick.
    squares = ShapesModule(
        ShapesParams(
            width=width,
            height=height,
            name="squares",
            shape="polygon",
            sides=4,
            count=18,
            radius=0.45,
            spread=0.022,
            rotation=lambda: 4.0 + 6.0 * f.kick,
            thickness_px=lambda: 1.5 + 2.0 * f.kick,
        )
    )
    # One palette and one finishing step for each scene
    pictures = [s.to(PaletteModule, palette="ice").finish(exposure=0.3) for s in (calm, squares)]
    # groove is near 1 while kicks are steady and near 0 otherwise.
    return ObliquePatch(audio_output=audio, tick_callback=lambda t: pictures[f.groove > 0.5])
```

The parts:

- `oblique_patch(width, height)` returns an `ObliquePatch`. `tick_callback(t)` returns the module to
  draw each frame.
- `audio_output=audio` is what gets played and what `--audio` replaces.
- `a.to(Module, ...)` feeds `a` into an effect. `a.mix(b, amount=..., op=...)` blends two pictures.
  Both take `name=`.
- `name=` sets the start of the keys of a module's values (`squares.count`). Without it the key
  comes from the class (`palette.shift`), and a second one gets `_2`.
- End with `.finish()`: bloom, then tone mapping and grain ([colour.md](colour.md)). Its values are
  keyed `bloom.*` and `grade.*`. `grade.exposure` is in stops.

## What makes it look good

Oblique has no look of its own: the artist decides. [What to look at](look/README.md) holds for any look, and
[references.md](look/references.md) says how to work from a direction, and which techniques suit hard-edged and soft
pictures.

Do:

- Find the rule before the effect: what is one mark, what decides if it is lit, what does the sound change?
- Make the picture out of the sound itself where you can: its samples, its spectrum, the count of its hits.
- For a picture of hard edges, draw in whole pixels and leave out `.finish()`: its bloom, tone map and grain turn
  white to grey and soften edges ([`projects/precise`](../projects/precise/README.md)). For library modules, end with
  `.to(GradeModule, tonemap="none", fringe=0.0, vignette=0.0, grain=0.0)`.
- Look at one frame at 1920x1080 and full size. On a sheet, fine lines turn grey.
- Name one form you can say in a few words, and let black surround it. `ShapesModule` gives precise
  rings, lines, grids, dots and polygons; `PaletteModule` colours them; `DisplaceModule`,
  `EchoModule`, `FlowFieldModule` and `SymmetryModule` turn them into something else.
- Break the centre: `FramingModule(look_at=..., place=..., zoom=...)` puts what matters off the middle and lets
  a form leave the frame.
- Where the look wants light and depth, `ReliefModule` lights a flat picture from the side, `StrokesModule` has a
  camera and haze, `MatteModule` puts one thing in front of another.
- Make sections differ in **form or density**: another shape, more or fewer lines, another scene.
  `groove` and `section` are how.
- Spend a hit on something small and sharp: a line width, a twist, a ripple, one bright edge.
- Keep one slow change going (a twist, a drift, a horizon that rises) so minute two differs from one.
- Use black and white, or one palette per scene.

Don't:

- Raise the brightness of the whole frame on each kick. It tires, and triggers `FLASH_RATE`.
- Stack sources that ignore each other, or fill the frame evenly with detail.
- Expect a slow trail (`FlowFieldModule`, `FeedbackModule`) to show a hit. Add the hit on top of it.
- Blend two generators on black with `MULTIPLY`: where the top is transparent the bottom shows
  through. Cut with `MatteModule`. To add two lights use `CompositeOp.LIGHT`, as `ADD` dims a transparent top. `DIFFERENCE` of two near-equal line fields gives moire.
- Trust the checks alone. `AUDIO_LINK` passes a flashing frame and can fail a good one whose hits
  are small. Look at the `--bursts kicks` strips.

## Music to picture

A value follows the music only if it is a function: `rotation=lambda: f.kick`. Writing
`rotation=f.kick` reads it once, at build time, and it never changes again.

Read these from one `AudioFeatures(audio)`; all are 0 to 1 unless noted.

| Music | Feature | Use it for |
| --- | --- | --- |
| Hits | `kick`, `hat` (1 at the hit, fading in about 0.1 s) | Short impulses: a burst, a flash, a size jump |
| One track of an Elektron machine | `box = elektron(); box["track 1"].hit`, `.level`, `.hits`, `.age` | Each sound its own part of the picture ([elektron.md](elektron.md#tracks-by-name)) |
| Weight and loudness | `energy`, `bass`, `mid`, `high` (smoothed) | Slow change: speed, size, brightness, trail length |
| Sections | `groove` (near 1 while kicks are steady), `section` (a count that goes up at each change) | Scene changes: swap or crossfade modules, palettes |
| Beats and bars | `BeatClock(bpm=126)`: `bar_phase`, `pulse()`, `over(16)`; follows the machine that plays, else counts at `bpm` | Movement in time with a sequencer ([elektron.md](elektron.md)) |
| Detail | `spectrum` (64 values), `tempo_bpm`, `beat_phase`, `kick_count` | Shapes, and things that step every N beats |

- Give hits a small share of the picture. A big brightness jump on every kick is tiring and can
  trigger `FLASH_RATE`.
- Keep a floor under slow values (`0.2 + 0.8 * f.energy`), so quiet parts are not black or frozen.
- To change scene at once, return another module from the tick:
  `tick_callback=lambda t: drop if f.groove > 0.5 else calm`. To crossfade, use
  `a.mix(b, amount=lambda: f.groove, op=CompositeOp.PASSTHROUGH_TOP)`: amount 1 shows `a`.
- For looks a performer switches between, give the patch `scenes` in place of `tick_callback`:
  `ObliquePatch(audio_output=audio, scenes={"calm": calm, "drop": Scene(drop, fade_s=2.0)})`. Call
  `oblique.go("drop")` from a param function to follow the music. Look at them all with
  `oblique sheet <patch> --scenes all`, and check each with `check --scene`. `Scene(drop, pattern="A02")`
  brings a scene up with a pattern of an Elektron machine.
- Modules get the time `t` themselves, so they move without audio.
- `Score(f)` has the drops and breaks (`drums`, `drop`, `since`) and the age of the last eight kicks (`kicks`);
  `Ease(value, seconds).to(target)` glides. Both are in `oblique`; see [blocks.md](blocks.md).
- Use nothing but the features and `t`: no wall clock, no unseeded random numbers. For randomness
  call `oblique.core.frame.rng()` inside the tick.

`test:groove` is 47 s at 126 BPM: an intro without kicks to 7.6 s, a drop to 22.4 s, a break to
30.5 s, then a second drop. Look at all four.

`test:phrases` is 48 s with no steady beat: sparse plucked notes to 12 s, a dense passage to 26 s, a hush to
33 s, then everything at once. `groove` and `section` stay at 0 in it and `Score` sees only stray hits, so take scene
changes from `energy`, `mid` and `high`. Look at it over this too unless the patch is only for music with a steady kick.

`--audio` takes `test:groove`, `test:phrases`,
`test:click120`, `test:silence`, `test:sweep` or a WAV, FLAC, AIFF or OGG file (inside the working
directory over MCP). `check` and `critique` use `test:groove` by default; `sheet`, `compare` and `render` use
what the patch opens.

## Values and ranges

- `oblique params projects.my_patch.patch` lists every key with its value and range.
  `oblique describe FeedbackModule` lists a module's ranges and defaults.
- A fixed value is **replaced** by `--set`. A value that is a function has `Kind` `scales`
  (`bound` in JSON): `--set` **multiplies** it, from 0 to 2, and 1 changes nothing.
- `--set` outside the range fails with `PARAM_OUT_OF_RANGE`, an unknown key with `PARAM_UNKNOWN`.
  `--params look.json` reads an object of key and number.
- What a function returns is not clamped to the range. Keep it inside yourself.
- A function for a whole-number value must return one: wrap it in `round()`, or the tick fails with
  `required argument is not an integer`.
- Choices such as `operation` or `transform_order` are not numbers: edit them in the file.
- `width` and `height` come from the factory's arguments. Never hard-code them.

`--set` is for trying. A value you keep belongs in `patch.py`.

## Modules that need more than values

Most sources take only their params. These need more:

| Module | What to pass |
| --- | --- |
| `UmbraModule` | `UmbraParams(audio=AudioFeatures(audio))`; see `projects/umbra/patch.py` |
| `SpectralVisualizerModule` | `SpectralVisualizerModule(params, FFTBands(audio, num_bands=512))` |
| `BandLines` | `BandLines(params, FFTBands(audio, num_bands=512), SpectralCentroid(audio))` |
| `MeshShroudModule` | `amplitude=1.0, fft_bands=FFTBands(audio, num_bands=64)` in its params |
| `MediaModule` | `file_path=` an image |

`FFTBands` is in `oblique.processing.fft_bands`, `SpectralCentroid` in
`oblique.processing.spectral_centroid`.

`FeedbackModule` builds up to near white with its default `feedback_strength` of 0.97 on bright lines;
start around 0.6.

## Reading a contact sheet

- Cells read left to right, then top to bottom, evenly spaced over the span. Each has its time as
  `m:ss.s`. By default: 24 cells over the whole track (at most 60 s; 8 s for a patch without audio).
- Under each row is that row's audio: the grey shape is loudness, an orange tick is a kick, a white
  triangle is the time of a cell. Find a quiet stretch and a loud one and compare the cells above.
- Ask: Is what the artist asked for there? Are the drop and the break different? Is anything
  black, clipped to white or a flat mush? Is there dark space to rest the eye, or is every pixel
  busy? Do cells from different times look different?
- Cells are far apart, so motion does not show. `--bursts kicks` adds strips of 8 consecutive
  frames at two kicks; `--bursts 9.5` at a time. The first frames of a strip should react to the hit.
- For detail, look at one frame large: `oblique render projects.my_patch.patch --t 12 --width 1280 --height 720`.
  A single frame runs only the 2 s before it (`--warmup`), so `section` and `kick_count` start over
  and it may show another scene than the sheet. Look at scene changes on the sheet, or raise `--warmup`.
  For movement, make a clip: add `--start 8 --duration 4 --output clip.mp4`.
- Zoom a sheet on a passage with `--start 8 --duration 4`.
- The numbers: `temporal` has the motion over all frames; `audio_reactivity.correlation` is how
  closely motion follows onsets in the sound. Use them to compare two versions, not as a score.
  Correlation does not tell you whether a kick is visible: look at the `--bursts kicks` strips.

## Comparing

`compare` renders two patches on the same moments: row A above row B. `deltas` is B minus A.

```bash
oblique compare projects.umbra.patch projects.umbra.patch --set-b grade.exposure=0.8
oblique compare git:HEAD:projects.my_patch.patch projects.my_patch.patch --start 8 --duration 16
```

`git:<rev>:<patch>` is the patch as committed at that revision, so it needs a commit. Without one,
keep a take before editing (`oblique take <patch> --note "before"`) and compare with `take:1:<patch>`.

## Findings and their usual fixes

`check` returns `status` `pass`, `warn` or `fail`; the command exits 1 on `fail`. Each finding has a
code, file, line and hint. `--strict` makes warnings fail. Go by the report, not by log lines on
standard error.

| Code | Usual fix |
| --- | --- |
| `PATCH_NOT_FOUND` | Run from the repository root, or give the path of the file. |
| `PATCH_IMPORT_FAILED` | Fix the syntax error or wrong import at the line given. |
| `PATCH_FACTORY_MISSING` | Define `oblique_patch(width, height)`, or name the function after `:`. |
| `PATCH_FACTORY_FAILED` | The factory raised: often a missing or misspelt argument. See the module table above. |
| `PATCH_TICK_FAILED` | A lambda or the tick raised during a frame. Fix the line given. |
| `SHADER_COMPILE`, `SHADER_NOT_FOUND`, `SHADER_INCLUDE_MISSING` | Fix your shader at the file and line given. |
| `MEDIA_NOT_FOUND` | Fix the path; relative paths are resolved from the working directory. |
| `UNIFORM_MISSING` | The shader expects a value Python does not send. In your own module, make the names match. |
| `UNIFORM_EXTRA` | Python sends a value the shader ignores. Harmless, but fix it in your own module. |
| `FRAME_BLANK` | Check `exposure`, `opacity`, mix amounts, and that the tick returns the last module of the chain. |
| `FRAME_NAN` | Guard divisions, `sqrt`, `log` and `pow` in your shader. |
| `FRAME_SATURATED` | Lower `exposure`, `bloom`, `feedback_strength`; use `SCREEN` rather than `ADD`. |
| `STATIC` | Drive something with time or a feature. |
| `NOT_AUDIO_REACTIVE` | Make a value a `lambda` that reads `AudioFeatures`, on a module that is on screen. |
| `FLASH_RATE` | Make hits smaller or smoother: less change of overall brightness per kick. |
| `TEXTURE_MEMORY` | Use fewer passes or modules. |
| `SLOW` | Use fewer passes, fewer particles or cheaper modules (`cost` in `describe`). Not measured on software GL. |

Leave no errors, and no warning that your own work caused.

## Leaving it for next time

1. Run `check` with `--duration 24` or more, and say which warnings remain and why.
2. Keep a take, and `note` what the artist chose and turned down, so that the next session does not ask again.
3. Mark the values worth riding with `controls(out, group="grade")` from `oblique.core.live_api`, before the
   `return`. `midi_map(20, "grade.exposure")` binds a knob.
4. Tell the artist what changed, how to run it (`oblique live projects.my_patch.patch`, which needs a screen), and
   what you did not manage.
