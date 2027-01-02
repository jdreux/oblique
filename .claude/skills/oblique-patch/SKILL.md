---
name: oblique-patch
description: Work on an Oblique patch (audio-reactive visuals) together with the artist, one change at a time. Use when asked to start, change, tune or look at a patch, a visual for a track or a set, or anything under projects/.
---

# Work on an Oblique patch

The artist directs. Read [docs/building-together.md](../../../docs/building-together.md) for how to work with them
and [docs/agent-guide.md](../../../docs/agent-guide.md) for the tools, the MCP tool names, how music becomes picture
and the usual fixes. Do not build a patch from start to finish on your own.

The look is the artist's to choose. What to look at in any look: `docs/look/README.md`.

**Be quick.** With a show running, an edit of the patch file is on screen in about a second, and the reload itself is the
check. Follow [the fast loop](../../../docs/building-together.md#the-fast-loop): no tests, lint, check, render, commit or
pull request before the artist has seen the change.

A round, from the repository root:

1. `oblique sketchbook projects.<name>.patch`: what was tried, said and chosen. Then look at the running show, or at
   `oblique sheet projects.<name>.patch`.
2. Take one thing the artist wants. If they paste a path such as `projects/<name>/patch.py#grade`, `oblique describe` with it
   says which module that is and where the code makes it. Otherwise `oblique light-path projects.<name>.patch` shows which module does what.
3. Offer it as options when the way is open: `live_offer` in a running show, else `oblique variations`. When they said
   exactly what they want, do that.
4. Edit `projects/<name>/patch.py`: swap a module, add one, set a value. Pick modules from
   `docs/catalog/index.md` and `docs/blocks.md`; `oblique describe <Name>`. End the chain with `.finish()`.
5. Read the result of the reload and look at the picture yourself (`live_watch` or `frame.grab`). Without a show,
   `oblique render projects.<name>.patch --t 12` and look at that.
6. Ask. Without a show, put it beside the version before (`oblique compare`). Keep a take of what they choose.
7. When they keep it, run `oblique check projects.<name>.patch --duration 24` and the patch's own test file, if it has
   one, while you go on. Commit at the end of the session, as `CLAUDE.md` says under "Patch edits".

For a new patch, `oblique new patch <name> --template audio` (or `elektron`, for the tracks of an Elektron machine
by name), or copy the nearest recipe in `docs/cookbook/index.md`. Get a rough version up first.

Use the toolkit's commands or tools. Do not write your own render scripts, and do not edit modules,
shaders or other projects for a patch.
