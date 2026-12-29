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
seconds, and what follows the music then stops; that is known, and package E4 changes it.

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
