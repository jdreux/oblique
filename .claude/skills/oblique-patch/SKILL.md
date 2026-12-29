---
name: oblique-patch
description: Build or change an Oblique patch (audio-reactive visuals) from a brief. Use when asked to make, adjust, tune or review a patch, a visual for a track or a set, or anything under projects/.
---

# Build an Oblique patch

Read [docs/agent-guide.md](../../../docs/agent-guide.md) and follow its loop. It has the commands and
MCP tool names, how to read a contact sheet, how to map music to picture and the usual fixes.

The short form, from the repository root:

1. Write down what the brief asks for: mood, colours, hits, slow change, section changes.
2. Pick modules from `docs/catalog/index.md`; `oblique describe <Name>`.
3. `oblique new patch <name> --template audio`, then edit `projects/<name>/patch.py`.
4. `oblique check projects.<name>.patch --duration 24`
5. `oblique critique projects.<name>.patch`, then open its images, look, and score them by
   `docs/look/rubric.md`.
6. Adjust (`oblique params`, `--set`), and `oblique compare` with the version before.
7. Hand over the patch, the check report, the sheet, your verdict and what remains open.

Use the toolkit's commands or tools. Do not write your own render scripts, and do not edit modules,
shaders or other projects for a patch.
