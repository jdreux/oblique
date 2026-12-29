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

Expected: the update prints 18 paths under `tests/golden/mac/` (frames 0, 15 and 45 of six
patches). Look at the images: none is blank or visibly broken, and they match their counterparts in
`tests/golden/llvmpipe/` apart from small shading differences. Commit `tests/golden/mac/`; then
`tests/test_golden.py` passes.

## F8 · Benchmark command

From the repository root, plugged in and with other heavy applications closed.

```bash
oblique bench --suite --size 1920x1080 --output docs/bench/baseline-mac.json
```

Expected: the command ends without an error, prints seven patches (six references and
`projects.umbra.patch`) and writes the file. Each `renderer` names the Apple GPU, not `llvmpipe`.
`gl_objects_per_frame` equals the value in `docs/bench/baseline-llvmpipe.json` for each patch; the
times are not comparable with it. Commit `docs/bench/baseline-mac.json`.
