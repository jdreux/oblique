# Oblique

Oblique turns music into live visuals. You write a patch in Python, out of modules that are GLSL shaders,
and it plays in time with a track, a sound input, MIDI or the clock of an Elektron machine. You can build
it on your own, or direct an AI agent that writes the code while the music plays.

![The light path of a patch: each module's live picture joined by lines on the left, the finished picture on the right, the inputs above and the track below](docs/readme/light-path.jpg)

*The light path of `projects.studies.shore`, live in the browser: what each module adds, from a plain ring to the
finished picture.*

- **See inside a patch.** Every module shows its own live picture, with what the sound moves.
- **Edit while it plays.** Save a patch or shader and it is on screen within a second. If the edit is broken, the
  last good version stays.
- **Start from 44 modules** and a [cookbook](docs/cookbook/index.md) of twelve small patches.
- **Play it.** Sliders, MIDI mapping, presets, scenes, blackout and freeze.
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

That opens the picture in a window and the panel in your terminal, with a test track made on first use. Press `v` in the panel
for the light path, and `q` twice to end the show. To play your own music:

```bash
UMBRA_TRACK=/path/to/set.wav oblique live projects.umbra.patch
UMBRA_DEVICE=Digitakt oblique live projects.umbra.patch      # a sound input, by part of its name
```

More to open:

| Patch | What it is |
| --- | --- |
| `projects.triptych.halo.patch` | A ring of light over black water. One of [three finished pieces](projects/triptych/README.md) |
| `projects.precise.bits` | The sound written out in binary. One of [four studies](projects/precise/README.md) in Oblique's leading look, best in full screen |
| `projects.studies.shore` | One of five studies of the [building blocks](docs/blocks.md) |
| `projects.demo.demo_scenes` | A patch with several scenes, on keys `1` to `3` |

## The panel

![The terminal panel: sliders for the values of a patch, charts of the kick and the energy, the log, and a status line](docs/readme/panel.png)

`oblique live` opens the panel in the terminal, and `oblique panel` opens it for a show that is already running. It has a
slider for each value the patch exposes, charts of what it hears, the log, and the frame rate and sound at the
bottom.

| Key | Does |
| --- | --- |
| arrows, mouse | Move a value; hold `shift` for larger steps |
| `/`, `a` | Filter the sliders; show every value of the patch |
| `v` | Open the light path in the browser |
| `b`, `f`, `ctrl+p` | Blackout, freeze, panic |
| `n`, `t` | Write a note about this moment; keep a take of the patch as it is |
| `1` to `9`, `s`, `M` | Go to a scene; save a preset; teach a MIDI control to a value |
| `q` twice | End the show |

## The light path

`oblique path projects.studies.shore` plays a patch without a window and opens its light path. For a running show,
press `v` in the panel. Light flows down the page, from the first module to the finished picture.

**Choose a module** to see it large, with its values, what goes into it and where it goes. **Full screen**, or `f`,
shows it alone at the full size of the patch.

![A chosen module, FlowField, shown large with its values, what it takes in and what it goes into](docs/readme/light-path-step.jpg)

**Choose an input** to light up the modules it drives. The row at the top has the sound, each feature that the patch
hears in it, the MIDI controls and the clock of your gear.

![The kick chosen in the row of inputs: its curve over the last four seconds, and the ring lit up as what it drives](docs/readme/light-path-inputs.jpg)

The page shows a patch and does not edit it. It takes some of the frame rate, and the show gets that back when you
close the page.

*These screenshots are from a machine without a graphics card, so their frame rates are far below those of a Mac.*

## Build with an agent

You direct, and the agent does the work while the music plays. It puts up options that you flip through in the
window. You mark moments with a note, loop a passage, and step back and forth between the takes you kept.

```bash
pip install --editable '.[mcp]'
claude mcp add oblique -- oblique mcp

oblique live projects.umbra.patch --with-agent
```

[Building a patch together](docs/building-together.md) explains the way of working, [the MCP page](docs/mcp.md) covers
other clients, and [the agent guide](docs/agent-guide.md) is for an agent that works from a written brief.

## Write a patch

Sound, modules and picture go one way: **input → processing → modules → output**. A patch is a function
`oblique_patch(width, height)` that joins them. `.to()` sends a module's picture into the next one, and
`.mix()` blends two:

<!-- runnable -->
```python
from oblique.core.oblique_patch import ObliquePatch
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio
from oblique.modules.audio_reactive.circle_echo import CircleEcho, CircleEchoParams
from oblique.modules.effects.blur_module import BlurModule
from oblique.modules.effects.feedback import FeedbackModule
from oblique.processing.fft_bands import FFTBands

def oblique_patch(width: int, height: int) -> ObliquePatch:
    audio = AudioFileInput(str(ensure_test_audio("groove")))  # or the path of your own file
    fft = FFTBands(audio, n_fft=1024)
    circle = CircleEcho(CircleEchoParams(width=width, height=height), fft)

    # Chain API: pipe through effects fluently
    scene = (
        circle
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
and [building blocks](docs/blocks.md) says which one to reach for. In the terminal:

```bash
oblique list-modules
oblique describe CircleEcho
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

`ensure_test_audio` makes `groove`, `click120`, `silence` or `sweep` the first time you use it.

### MIDI and Elektron machines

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

To steer a running show from another shell, use `oblique ctl`
([control protocol](docs/control-protocol.md)):

```bash
oblique ctl params.set key=grade.exposure value=1.4 ramp_s=2
```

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
python -m pytest
ruff check .
```

| Folder | Holds |
| --- | --- |
| `oblique/` | The package: engine, modules, inputs, processing, toolkit, panel and light path |
| `projects/` | Patches: Umbra, the triptych, the precise studies, studies, cookbook and demos |
| `docs/` | Guides, module catalogue and cookbook |
| `tests/`, `evals/` | The test suite; briefs for judging what agents build |
| `tools/` | Developer scripts |

[CLAUDE.md](CLAUDE.md) has the architecture, the conventions and the checklist for a new module.

## Licence

[MIT, with a request for credit](LICENSE.md).
