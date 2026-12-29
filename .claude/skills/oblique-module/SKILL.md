---
name: oblique-module
description: Write a new Oblique visual module (Python class plus GLSL shader) or change one. Use when the built-in modules cannot make the picture that is wanted, or when asked for a new effect, generator or shader.
---

# Write an Oblique module

First check that no built-in module, or chain of them, already does it: `docs/catalog/index.md`.

Read in [CLAUDE.md](../../../CLAUDE.md): "Creating a New Module", "Module Parameters", "Shader
System", "Determinism" and the "New Module Checklist". `oblique/modules/effects/feedback.py` shows a
texture input and history.

From the repository root:

1. `oblique new module <Name> --category <category>` (category `effects` takes a texture input).
   It writes the module, its shader and a test that already pass.
2. Edit them. Declare numbers with `param()`, read them with `self.value("x")`, and prefix uniforms
   with `u_`. No wall clock and no unseeded randomness.
3. `python -m pytest tests/modules/test_<snake_name>.py`
4. Put it in a patch and run the loop of [docs/agent-guide.md](../../../docs/agent-guide.md). Run
   `oblique check` on that patch: no `UNIFORM_MISSING` or `UNIFORM_EXTRA` for your shader, and no
   `FRAME_NAN`.
5. `oblique describe <Name>` shows the ranges and text you declared.
6. `oblique catalog` rebuilds `docs/catalog/`, so the new module has a picture there.
