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
