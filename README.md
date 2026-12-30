# Oblique – Modular AV Synthesizer

Oblique is a Python-orchestrated, Shadertoy-style engine for real-time, audio-reactive
visuals. It targets artists who want to pair live music with live visuals and includes
bindings for external devices such as Elektron gear.

## How it Works

Oblique follows a simple flow: **Input → Processing → AV Modules → Output**

- **Input** – Audio files, live audio, MIDI, or time signals
- **Processing** – Feature extraction, normalization and event detection
- **AV Modules** – Fragment-shader based visual units with a registry of 20+ built-in modules
- **Output** – Real-time window or headless rendering to PNG/video

### AV Modules

Modules follow the Shadertoy rendering model: a stock vertex shader drives a
full-screen quad while the fragment shader contains the creative logic. Modules may
use ping-pong buffers for feedback and additional off-screen passes (`TexturePass`)
for intermediate compositing. All modules are registered via the `@oblique_module`
decorator and discoverable through the CLI.

### Patches

A **patch** is a function `oblique_patch(width, height)` that returns an `ObliquePatch`
describing the inputs and AV module to run. Here's a patch using the chain API:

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

Save it as `my_patch.py` and run `oblique render my_patch.py --t 2 --output /tmp/frame.png`.

## Key Features

- **Chain API** – Compose modules fluently with `.to()` and `.mix()` instead of nested constructors
- **Module Registry** – 20+ built-in modules discoverable via `oblique list-modules` and `oblique describe`
- **Headless Rendering** – Export single frames, PNG sequences, or video via `oblique render`
- **Frame Analysis** – Diagnostic metrics (brightness, color, motion, perceptual hashing) for rendered output
- **Audio-reactive** analysis and feature extraction
- **Hardware integration** with external devices (e.g. Elektron gear)
- **Hot reload** – Edit shaders and patches while they run; a broken edit leaves the last good version on screen
- **Debug mode** – `--debug` reports extra/missing uniforms at runtime
- **GPU-native** GLSL rendering with pooled, reused render targets
- **Performance** – 60 FPS @ 1080p on Apple Silicon

## Quick Start

Oblique needs Python 3.11 or newer. On Linux, see the Linux setup in [CLAUDE.md](CLAUDE.md).

```bash
# Create a virtual environment
python3 -m venv venv
source venv/bin/activate

# Install Oblique
pip install --editable .

# List available modules
oblique list-modules

# Describe a module
oblique describe CircleEcho

# Launch a demo patch. The audio demos play a bundled test track;
# set OBLIQUE_DEMO_TRACK=/path/to/file.wav to use your own
oblique start projects.demo.demo_audio_file

# Headless render a single frame
oblique render projects.demo.demo_audio_file --t 1.0 --output /tmp/frame.png

# Render with frame analysis stats
oblique render projects.demo.demo_audio_file --t 1.0 --inspect

# The frame 30 s into a track: the audio moves with the picture
oblique render projects.demo.demo_audio_file --t 30 --audio test:groove --output /tmp/frame.png

# Export a video with its sound (needs ffmpeg; add --no-audio for picture only)
oblique render projects.demo.demo_audio_file --start 10 --duration 3 --fps 30 --output /tmp/preview.mp4

# Launch with options
oblique start projects.demo.demo_audio_file --width 1920 --height 1080 --fps 60 --hot-reload-shaders

# Live mode: control panel, file watching and hot reload
oblique live

# Custom factory function
oblique start my_project.live:build_patch

# Read and steer a running show from another shell (docs/control-protocol.md)
oblique ctl --list
oblique ctl params.set key=grade.exposure value=1.4 ramp_s=2
```

`--audio` takes `test:<groove|click120|silence|sweep>` or a WAV/FLAC/AIFF/OGG file and
replaces the patch's own audio, so a patch that opens a sound card renders without one.
A single frame is preceded by 2 seconds of run-up so trails and analysis are settled
(`--warmup` changes that); sequences and video start at their first frame.

Patches written before the code moved into the `oblique` package import `core`, `modules`,
`inputs` or `processing` directly. Convert them with
`python tools/migrate_imports.py <file or directory>`.

## Building a Patch with an Agent

You direct, and an agent does the work while the music plays. Open the patch with
`oblique live projects.umbra.patch --with-agent` and connect the agent with
`claude mcp add oblique -- oblique mcp`. It puts up options that you flip through in the window, you mark
moments with a note, go round one passage, and step back and forth between kept versions.
See [docs/building-together.md](docs/building-together.md).

## Current Limitations

- Optimised for Apple Silicon with Metal-backed OpenGL
- Requires GLSL **330 core** shaders
- No cross-platform support at the moment

## Audio Input

Audio sources are configured inside project files. Helper utilities make
device discovery straightforward:

<!-- runnable -->
```python
from oblique.inputs.audio.core import audio_device_like


def digitakt_input():
    """An AudioDeviceInput for the first device whose name matches the pattern."""
    return audio_device_like("Digitakt")
```

`AudioDeviceInput` captures from a live audio device or interface. For file-based
audio, use `AudioFileInput`:

<!-- runnable -->
```python
from oblique.inputs.audio.core.audio_file_input import AudioFileInput
from oblique.inputs.audio.testsignals import ensure_test_audio

audio = AudioFileInput(str(ensure_test_audio("click120")), chunk_size=1024)
```

`ensure_test_audio` synthesises `groove`, `click120`, `silence` or `sweep` on first use
and caches it under `~/.cache/oblique/audio/` (`$OBLIQUE_CACHE_DIR/audio/` if set).

## Modules

Modules are self-contained Python classes inheriting from `BaseAVModule`, each
paired with a GLSL fragment shader. All modules are decorated with `@oblique_module`
for registry discovery.

### Shader Loader & Includes

Shaders are preprocessed before compilation using a lightweight loader that resolves
`#include` directives. Includes can point to other files in `oblique/shaders/` using
`#include "path/to/file.glsl"` or pull from the vendored [LYGIA](https://github.com/patriciogonzalezvivo/lygia)
library via `#include <lygia/path/to/file.glsl>`.

## MIDI Input

`MidiInput` captures real-time MIDI messages using `mido`. It buffers note and control events
and listens for transport commands such as clock and start/stop to track playback state and
estimate tempo.

A running show follows the clock and the patterns of an Elektron machine or another sequencer; see
[docs/elektron.md](docs/elektron.md).

## Testing

```bash
pip install -e '.[dev]'
python -m pytest
python -m pytest --cov  # with coverage
```

## Repository Structure

```
oblique/                 # repository root
├── oblique/             # the Python package
│   ├── cli.py           # Command line: parses, calls the toolkit, prints
│   ├── toolkit/         # Every capability as one typed function; the commands are built from it
│   ├── launch.py        # What `oblique start` and `oblique live` run
│   ├── live.py          # Live mode entry point
│   ├── core/            # Engine loop, renderer, registry, frame analysis, patch definitions
│   ├── control/         # The control socket of a running show, and what `start` and `live` share
│   ├── inputs/          # Audio, MIDI, and device input sources
│   ├── modules/         # AV modules paired with GLSL shaders
│   ├── processing/      # Signal processing operators
│   ├── shaders/         # Shared GLSL snippets
│   └── external/        # Third-party resources (e.g. vendored LYGIA shader library)
├── projects/            # Example patches and experiments
├── tools/               # Developer scripts (migrate_imports.py)
├── docs/                # Project notes
├── tests/               # Test suite
├── pyproject.toml       # Packaging metadata and CLI entry points
└── README.md
```
