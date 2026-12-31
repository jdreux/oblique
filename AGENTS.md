# Agent Guide

See [CLAUDE.md](CLAUDE.md) for setup, commands, architecture, conventions, and module creation guide.

To build a patch with a person who directs, follow [docs/building-together.md](docs/building-together.md).
[docs/agent-guide.md](docs/agent-guide.md) has the tools, how patches work and the usual fixes, with a shell or over MCP.

The artist's comments on a patch are in `sketchbook/<patch file's name>/journal.jsonl` beside it, one JSON object per line.
[Answering the artist's comments](docs/building-together.md#answering-the-artists-comments) says how to take them up.

## Rules for implementing agents

These apply to every work package of the rework.

**Before starting**

1. Read `CLAUDE.md`, `AGENTS.md`, the package spec, and every file the spec names.
2. Confirm every package in “Needs” is merged into `main`. If one is not, stop.
3. Branch from the latest `main` as `rework/<id>-<short-name>`, for example `rework/t2-audio-timeline`.

**Environment (Linux container)**

```bash
sudo apt-get install -y libasound2-dev libportaudio2 xvfb ffmpeg
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
export LIBGL_ALWAYS_SOFTWARE=1 OBLIQUE_REQUIRE_GPU=1
python tools/checks.py
```

`tools/checks.py` runs lint, the format check and the core tests, over several processes. Run it before every commit and
merge. The extended tests (`python tools/checks.py --extended`) are only for a major release, such as `rework` becoming
`main`: do not run them for a package or a fix. "Tests" in `CLAUDE.md` says which suite a new test belongs in.

To run some of the tests, use `python -m pytest <file>`, never a bare `pytest` from the system path.

**Definition of done**

1. Every “Accept when” check in the spec passes, and the pull request shows the command and its output for each.
2. `python tools/checks.py` passes: the core tests with no failures and no skipped graphics tests, lint and format.
3. Golden frames are unchanged, unless the spec says “goldens change”. Then the pull request shows before and after images.
4. `ruff check` is clean on every file the package touched.
5. New behaviour has tests. A changed command updates `CLAUDE.md` and `--help`.
6. The pull request title is `[<id>] <package name>`, and its body lists anything that differs from the spec.

**Never**

- Skip, delete or loosen a test or a golden frame to get green.
- Add a dependency the spec does not name.
- Rename or change a signature listed under “Interfaces” in any spec, merged or not.
- Edit modules, shaders or files under `projects/` that the spec does not name. Never touch `oblique/external/lygia`.
- Put logic in `oblique/cli.py` or the MCP server. Both only parse input, call the toolkit and print.
- Use wall-clock time, unseeded randomness, or `print` inside the render path.

**Stop and report, do not improvise, when**

- The spec contradicts the code, or names a file or function that is not there.
- A check cannot pass without work the spec lists as out of scope.
- The same check has failed after two different fixes. The package moves up one model tier.
- The package needs a Mac. Finish everything that can be proven in the container, then write the “Mac check” section with exact commands and expected results. It merges after that check is run.

## Until the rework is merged

This section is an addition to the rules above, and takes precedence over them while it applies.

- The branch `rework` stands in for `main`.
- Package branches are named `rework-<id>-<short-name>`, for example `rework-t2-audio-timeline`.
- Mac checks are recorded in [docs/mac-checks.md](docs/mac-checks.md) instead of blocking the merge.
