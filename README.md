# Oblique

Oblique turns music into live visuals. You write a patch in Python, out of modules that are GLSL shaders,
and it plays in time with a track, a sound input, MIDI or the clock of an Elektron machine. You can build
it on your own, or direct an AI agent that writes the code while the music plays.

![The light path of a patch: a map of every module's live picture, joined by lines, with the finished picture last and largest](docs/readme/light-path.jpg)

*The light path of `projects.studies.shore`, live in the browser: what each module adds, from a plain ring to the
finished picture.*

- **See inside a patch.** Every module shows its own live picture, with what the sound moves.
- **Edit while it plays.** Save a patch or shader and it is on screen within a second. If the edit is broken, the
  last good version stays.
- **Start from 44 modules** and a [cookbook](docs/cookbook/index.md) of twelve small patches.
- **Play it.** MIDI mapping, presets, scenes, blackout and freeze.
- **Render it.** Frames and videos with sound, in time with the music, without opening a window.
- **Work with an agent.** Every tool is also served over MCP.

## Quick start

Oblique is made for Macs with Apple Silicon and needs Python 3.11 or newer. For Linux, see the setup in
[CLAUDE.md](CLAUDE.md#linux-containers-and-ci).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --editable .

oblique live projects.umbra.patch
```

That opens the picture in a window, with a test track made on first use, and the log in your terminal. Add `--path`
for the light path in your browser. Close the window to end the show. To play your own music:

```bash
UMBRA_TRACK=/path/to/set.wav oblique live projects.umbra.patch
UMBRA_DEVICE=Digitakt oblique live projects.umbra.patch      # a sound input, by part of its name
```

On a Mac you can also play patches from an app, without the terminal: `macos/build.sh` builds `Oblique.app`
([more](macos/README.md)).

More to open:

| Patch | What it is |
| --- | --- |
| `projects.edge.patch` | The main demo: one slanted line, and its light printed four ways. Plays its own track, or an [Elektron machine](projects/edge/README.md) |
| `projects.triptych.halo.patch` | A ring of light over black water. One of [three finished pieces](projects/triptych/README.md) |
| `projects.precise.ratio` | Patterns from one whole-number sum. One of [two studies](projects/precise/README.md) drawn pixel by pixel, best in full screen |
| `projects.studies.shore` | One of ten studies of the [building blocks](docs/blocks.md) |
| `projects.demo.demo_scenes` | A patch with several scenes, to choose from on its light path |

## While it plays

In the output window, `b` is blackout, `f` freezes the picture and `ctrl+p` is panic. Everything else goes through
`oblique ctl` from a second shell, or a MIDI controller:

```bash
oblique ctl params.list                                       # every value of the patch, such as Umbra's below
oblique ctl params.set key=grade.exposure value=1.4 ramp_s=2
oblique ctl midi.learn key=grade.exposure                     # then move a knob
oblique ctl scene.go name=drift                               # in a patch with scenes
oblique ctl preset.save name=warm
oblique ctl note.add text="colder, more empty space"
oblique ctl quit
```

[The control protocol](docs/control-protocol.md) describes every method.

## The light path

`oblique path projects.studies.shore` plays a patch without a window and opens its light path. For a running show,
run `oblique path` without naming a patch. It is a map: light flows across it, from
the first module to the finished picture. Drag to move, scroll or pinch to go closer, and press `0` for the whole patch.

**Choose a module** to open its panel, with a larger picture, its dials, what feeds it and what it feeds. Turn a dial by
dragging it up or down. It changes the running show and not the patch's files, and a double click gives the value back to
the patch. **Full screen**, or `f`, shows the module alone at the full size of the patch, or at 1440p or 4K if
**Resolution** in the settings says so. In a large patch, modules of a
kind are stacked: choose a stack to open it.

![A chosen module, FlowField, centred on the map, with its larger picture and its dials in the panel](docs/readme/light-path-step.jpg)

**Swap**, or `s`, shows what else fits in the place of a module, live and fed by the same light. Click one to use it. **Drop**, or
backspace, takes the module out. `⌘Z` undoes either. The patch's files stay as they are until you hand the changes to your agent,
[who writes them into the code](docs/building-together.md#the-light-path-in-the-browser).

![Choosing what to swap FlowField for: the panel shows what fits in its place, each drawn live](docs/readme/light-path-swap.jpg)

**Save state**, or `y`, marks a place to try things from, and **Reload**, or `n`, snaps back to it: modules and values, as
often as you like, until the show ends.

**Presets**, or `p`, keeps all values under a name and moves back to them, at once or over some seconds. **Blackout**, or `b`,
turns the output black while the map goes on. **Settings**, or `⌘,`, has the resolution, the sound, the MIDI inputs and what is
mapped to them. Every button shows its key, and `?` lists them all. To play either from a controller, or a dial, press `m`, click it, and move the
knob or press the pad that should do it.

**Back** returns to what you chose before, and `?` lists the keys. On the track, the sound so far is
lighter than what is to come. Live sound has no track, so the page keeps the last two minutes of it.

**Choose an input** to light up the modules it drives. **Inputs**, or `i`, shows them: the sound, each feature that the patch
hears in it, the MIDI controls and the clock of your gear.

**Plug in an Elektron machine** and the page offers its sound: one click puts it in the place of the patch's own, and
shows every track by name with its loudness ([more](docs/elektron.md#on-any-patch-from-the-map)).

![The kick chosen among the inputs: its curve over the last four seconds, and the ring lit up as what it drives](docs/readme/light-path-inputs.jpg)

The page does not edit the patch's files. It takes some of the frame rate, and the show gets that back when you
close the page.

## Build with an agent

You direct, and the agent does the work while the music plays. It puts up options that you flip through on
the picture. You mark moments with a note, loop a passage, and step back and forth between the takes you kept.

```bash
pip install --editable '.[mcp]'
claude mcp add oblique -- oblique mcp

oblique live projects.umbra.patch --with-agent
```

[Building a patch together](docs/building-together.md) explains the way of working, [the MCP page](docs/mcp.md) covers
other clients, and [the agent guide](docs/agent-guide.md) tells your agent how patches work.

## Write a patch

Sound, modules and picture go one way: **input → processing → modules → output**. A patch is a function
`oblique_patch(width, height)` that joins them. `.to()` sends a module's picture into the next one, and
`.mix()` blends two:

<!-- runnable -->
```python
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.spectral_visualizer import SpectralVisualizerModule, SpectralVisualizerParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.processing.fft_bands import FFTBands

def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))  # or the path of your own file
    fft = FFTBands(audio, num_bands=64)
    params = SpectralVisualizerParams(width=width, height=height, num_bands=64)
    spectrum = SpectralVisualizerModule(params, fft)

    # Chain API: pipe through effects fluently
    scene = (
        spectrum
        .to(BlurModule, kernel_size=5)
        .to(FeedbackModule, feedback_strength=0.92)
    )

    def tick(t: float):
        return scene

    return ObliquePatch(audio_output=audio, tick_callback=tick)
```

Save it as `my_patch.py` and run `oblique live my_patch.py`, or start from a template that already passes the
checks with `oblique new patch my_patch --template audio`.

### Modules

![Six moments of the five studies](docs/blocks/studies.jpg)

*The studies in `projects/studies/`, made of the building blocks.*

A module is a Python class with a fragment shader. The [catalogue](docs/catalog/index.md) shows them all in pictures,
and [building blocks](docs/blocks.md) says which one to reach for. From a shell:

```bash
oblique list-modules
oblique describe CalabiYau
oblique new module Halo --category generative      # a module of your own
```

Shaders can include the shared files in `oblique/shaders/` with `#include "path/to/file.glsl"`, and the bundled
[LYGIA](https://github.com/patriciogonzalezvivo/lygia) library with `#include <lygia/path/to/file.glsl>`.

### Sound

Use a WAV, FLAC, AIFF or OGG file:

<!-- runnable -->
```python
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio

audio = AudioFileInput(str(ensure_test_audio("click120")), chunk_size=1024)
```

Or a live input, found by part of its name (`oblique list-devices` shows them):

<!-- runnable -->
```python
from oblique.inputs.audio.core import audio_device_like


def digitakt_input():
    """An AudioDeviceInput for the first device whose name matches the pattern."""
    return audio_device_like("Digitakt")
```

`ensure_test_audio` makes `groove`, `phrases`, `click120`, `silence` or `sweep` the first time you use it.

### MIDI and Elektron machines

`elektron()` hears an Elektron machine with its channels already named: `box["track 1"].hit` flashes with the first
track. `oblique new patch my_patch --template elektron` makes a patch that does.

A running show listens to every MIDI input, or only to those you name with `--midi`. Controls can be mapped to
values, and the clock and pattern changes of an Elektron machine, or of any sequencer that sends them, can drive the
beat and the scenes. See [Playing with an Elektron machine](docs/elektron.md).

## Render and check

These work without a window:

```bash
# One frame, 30 s into the track
oblique render projects.umbra.patch --t 30 --output /tmp/frame.png

# A video with its sound (needs ffmpeg)
oblique render projects.umbra.patch --start 10 --duration 3 --fps 30 --output /tmp/preview.mp4

# The whole patch over the music, in one image
oblique sheet projects.umbra.patch --audio test:groove

# Is the patch sound? Where does the time go?
oblique check projects.umbra.patch
oblique profile projects.umbra.patch
```

`--audio` takes a sound file or `test:groove` and replaces the patch's own sound, so a patch made for a live input renders
too. `oblique --help` lists every command, and [CLAUDE.md](CLAUDE.md#commands) shows each with examples.

## Where it stands

- On an M1 Pro, Umbra and the three triptych pieces held about 60 fps at 1080p for a minute each.
- In a [25-minute run](docs/gates/gate3.md) there, Umbra averaged 58 fps with no errors and no sound stops. One
  20-second stretch fell to between 33 and 44 fps, and the cause is not known.
- The 60-minute stage rehearsal, a real MIDI controller and Elektron machines are still to be tested;
  [the list of live tests](docs/mac-checks.md) says what is left.
- macOS on Apple Silicon is the target. Linux is used for tests and rendering. Windows is not supported.
- Patches from before the code moved into the `oblique` package need their imports converted:
  `python tools/migrate_imports.py <file or directory>`.

## Develop

```bash
pip install --editable '.[dev]'
python tools/checks.py              # lint, format and the core tests
python tools/checks.py --extended   # and the slow ones, before a major release
```

| Folder | Holds |
| --- | --- |
| `oblique/` | The package: engine, modules, inputs, processing, toolkit, control socket and light path |
| `projects/` | Patches: Umbra, the triptych, the precise studies, studies, cookbook and demos |
| `docs/` | Guides, module catalogue and cookbook |
| `tests/` | The test suite |
| `tools/` | Developer scripts |

[CLAUDE.md](CLAUDE.md) has the architecture, the conventions and the checklist for a new module.

## Licence

[MIT, with a request for credit](LICENSE.md).
