# MCP server

`oblique mcp` serves the toolkit to any Model Context Protocol client over stdio. The tools are the
ones `oblique tools` lists, with the same names, arguments and results.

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
