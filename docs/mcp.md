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
| `live_set_param` | write | `params.set` | `session`, `key`, `value`, `ramp_s` |
| `live_reload` | write | `reload`, and reports `ok` or `failed` with the errors | `session` |
| `live_scene_go` | write | `scene.go` | `session`, `name`, `fade_s` |
| `live_preset_load` | write | `preset.load` | `session`, `name`, `morph_s` |
| `live_start` | write | Runs `oblique start` as a process of its own | `patch`, `width`, `height`, `fps` |
| `live_stop` | write | Stops a show this server started | `session` |

The write tools answer `LIVE_CONTROL_DISABLED` unless the server was started with
`--allow-live-control`. Give it only when the performer agrees, since the audience sees every change:

```bash
claude mcp add oblique -- oblique mcp --allow-live-control
```

Blackout, panic and quit are not offered. `live_stop` leaves every show alone that this server did
not start (`SESSION_NOT_OWNED`). A show from `live_start` goes on when the server ends; stop it
first, or with `oblique ctl quit --session PID`. It is then the show started last, which is the one
`oblique ctl` picks unless told otherwise. What it prints goes to the `log` file
in the result. A show that does not start is an error with the show's own code and the end of that log.

Other errors are the control protocol's, such as `SESSION_NOT_FOUND`, `PARAM_UNKNOWN` and
`METHOD_NOT_AVAILABLE` for a method this show does not have.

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

- `oblique://guide`: `docs/agent-guide.md`
- `oblique://catalog`: `docs/catalog/catalog.json`

Each is read from the working directory, or else from the Oblique repository.

## Working directory

Relative paths are resolved against `--workdir` (the current directory by default). A call that names
a path outside it is refused: patch files, `git:<rev>:<file>`, audio files, `out_dir`, `output`,
`params`, `record`, `dest` and the `compare` file of `bench`. Module references such as `projects.umbra.patch`
are looked up by Python and are not restricted.

This keeps a client's arguments inside the folder. It is not a sandbox: a patch is Python code and
runs with your permissions.

## Edits between calls

The server stays running and keeps one GPU context. A patch file, a shader or an include that changes
between two calls is read again. Other Python files that a patch imports, and built-in modules already
loaded, are not: restart the server after editing them.
