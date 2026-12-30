# MCP server

`oblique mcp` serves the toolkit to any Model Context Protocol client over stdio. The tools are the
ones `oblique tools` lists, with the same names, arguments and results. The
[`live_*` tools](#running-shows) have no command of their own.

## Setup

Install the optional extra, from a source checkout:

```bash
pip install -e '.[mcp]'
```

Claude Code:

```bash
claude mcp add oblique -- oblique mcp
```

Any client that takes a JSON configuration:

```json
{
  "mcpServers": {
    "oblique": {
      "command": "oblique",
      "args": ["mcp", "--workdir", "/path/to/your/project"]
    }
  }
}
```

`oblique` must be on the client's `PATH`; inside a virtual environment give the full path,
such as `/path/to/.venv/bin/oblique`.

## Running shows

These tools reach shows that `oblique start` or `oblique live` run on this machine, over their
[control socket](control-protocol.md). A show is named by its `session` handle, its process id as
text. There is no current show: take the handle from `live_sessions` or `live_start`.

| Tool | Kind | Does | Arguments |
| --- | --- | --- | --- |
| `live_sessions` | read | Lists running shows | none |
| `live_get_params` | read | `params.list` | `session` |
| `live_grab_frame` | read | `frame.grab`, returned as an image | `session`, `max_width`, `out_dir` |
| `live_stats` | read | `stats.get` | `session` |
| `live_machines` | read | `machine.list`: the named channels of the Elektron machine in use | `session` |
| `live_watch` | read | A strip of frames over the next seconds | `session`, `seconds`, `frames` |
| `live_feedback` | read | What the artist said, chose and set since an entry; can wait for it | `session`, `since`, `wait_s` |
| `live_offer` | write | `options.offer`: options the artist flips through | `session`, `options`, `question` |
| `live_reset_params` | write | `params.reset`: lets the files decide again | `session`, `keys` |
| `live_take_save` | write | `take.save`: keeps files, values and a picture beside the patch | `session`, `note` |
| `live_take_go` | write | `take.go`: goes to a take, and writes the patch's files | `session`, `number` |
| `live_loop` | write | `loop.set`, or `loop.clear` without times | `session`, `start`, `end` |
| `live_set_param` | write | `params.set` | `session`, `key`, `value`, `ramp_s` |
| `live_reload` | write | `reload`, and reports `ok` or `failed` with the errors | `session` |
| `live_scene_go` | write | `scene.go` | `session`, `name`, `fade_s` |
| `live_preset_load` | write | `preset.load` | `session`, `name`, `morph_s` |
| `live_start` | write | Runs `oblique start` as a process of its own | `patch`, `width`, `height`, `fps` |
| `live_stop` | write | Stops a show this server started | `session` |

The write tools work on a show that the artist opened to an agent, with `oblique live <patch> --with-agent`
(`with_agent` in `live_sessions`). That is the way to [build a patch together](building-together.md).

For any other show they answer `LIVE_CONTROL_DISABLED`, unless the server was started with
`--allow-live-control`. `live_start` always needs it. Give it only when the performer agrees, since the
audience sees every change:

```bash
claude mcp add oblique -- oblique mcp --allow-live-control
```

The show enforces this too: the server connects as `watch`, `agent` or, with `--allow-live-control`, `artist`, and
the show refuses what that [role](control-protocol.md#who-may-do-what) may not do. The same section says what this
does not hold: an agent that also has a shell outside a sandbox can do whatever you can.

Blackout, panic and quit are not offered. `live_stop` leaves every show alone that this server did
not start (`SESSION_NOT_OWNED`). A show from `live_start` goes on when the server ends; stop it
first, or with `oblique ctl quit --session PID`. It is then the show started last, which is the one
`oblique ctl` picks unless told otherwise. What it prints goes to the `log` file
in the result. A show that does not start is an error with the show's own code and the end of that log.

Other errors are the control protocol's, such as `SESSION_NOT_FOUND`, `PARAM_UNKNOWN` and
`METHOD_NOT_AVAILABLE` for a method this show does not have.

## Limits

One call at a time runs, so one that asks for too much would hold up all others. The command line has none of
these limits.

- **Time:** a call is ended after 600 seconds, with `TIME_LIMIT`, and the next one runs as usual. `oblique mcp
  --time-limit SECONDS` changes it; without a graphics card long videos need more. A call that the client takes back
  is ended too. Ending works between steps of Python code. A call that is stuck in something else, such as a sleep or
  a shader that never finishes, is given up 20 seconds later, and every call after it is refused until you
  restart the server.
- **Arguments:** the input schemas give the least and most of sizes (4096 pixels a side), `fps` (120), `duration` and
  `warmup` (600 s), times, `frames`, `columns` and `rows`.
- **In all:** a call may draw 20 billion pixels (ten minutes of 720p at 30 fps) and keep 125 million in memory (60
  frames of 1080p), which counts for sheets, GIFs, `check_patch` and `render_video` with `metrics`.

Memory that a patch itself takes is not limited.

## What a call returns

- `structuredContent`: what the command prints under `--json` as `result`.
- One line of text, then one image for each picture in the result (a contact sheet, a frame, a module
  preview, or the sheet and bursts of `critique`). Images are PNG with the long edge at most 1568 pixels, or JPEG when the PNG is over 1 MB.
- A failure is a result with `isError: true`, the text `CODE: message. hint` and the error object as
  `structuredContent`.

`critique` returns the rubric as `rubric` and the shape of a verdict as `verdict_schema`. Look at its
images, score them, write the verdict to a file in the working directory and call `critique` again with
`record` set to that path. See [look/README.md](look/README.md).

## Resources

- `oblique://building-together`: `docs/building-together.md`
- `oblique://guide`: `docs/agent-guide.md`
- `oblique://catalog`: `docs/catalog/catalog.json`

Each is read from the working directory, or else from the Oblique repository.

## Prompts

`build_together` (`patch`, and `idea` if there is one) starts a session in which the artist directs. In Claude
Code it is `/mcp__oblique__build_together`.

## Working directory

Relative paths are resolved against `--workdir` (the current directory by default). A call that names
a path outside it is refused: patch files, `git:<rev>:<file>` and `take:<number>:<file>`, also in the `options` of `variations`, audio files, `out_dir`, `output`,
`params`, `record`, `dest` and the `compare` file of `bench`. Module references such as `projects.umbra.patch`
are looked up by Python and are not restricted, except where a tool writes beside the patch (`note`,
`take_save`, `take_restore`): there the file has to be inside too.

For `git:<rev>:<file>` the path counts as it is written, whatever links there are now, and a patch that was
a link out of the repository at that revision is refused. Hooks of the repository do not run.

This keeps a client's arguments inside the folder. It is not a sandbox: a patch is Python code and
runs with your permissions.

## Edits between calls

The server stays running and keeps one GPU context. A patch file, a shader or an include that changes
between two calls is read again. Other Python files that a patch imports, and built-in modules already
loaded, are not: restart the server after editing them.
