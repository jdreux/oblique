# Gate 2: a fresh agent builds a patch

A fresh agent session, with only the repository's docs and tools and no scripts of its own, builds a
patch from a written brief using existing modules. The brief and both patches are no longer kept; they are in
[the repository's history](https://github.com/jdreux/oblique/tree/77043a3/evals). Trial 1 has a
shell. Trial 2 uses the MCP server alone for every Oblique action, and its client's file editor to
write the patch.

A trial passes when the patch has no `check` errors, the agent wrote no scripts and changed no
module or shader, and the contact sheet answers the brief.

## Result

Met in the Linux container on 2026-12-29, with one reservation: trial 2 did not use a native MCP
client. That run is dropped: agents no longer build patches from a brief. A session with a native client is number 7 in
[mac-checks.md](../mac-checks.md#7-building-a-patch-together).

Both trials were run by fresh Sonnet agents on commit `9d6b9a4`, the A10 branch before the engine
work (Phase 3) was merged into it. The check reports and sheets below were made again after the merge:
`oblique check <patch> --duration 24 --json`, and a sheet that looked the same as the trial's.
Frame rate at 1920x1080, which the brief asks for, was not measured (software renderer).

## Trial 1: shell

- Date, model and commit: 2026-12-29, Sonnet, `9d6b9a4`. A shell, the repository's docs and tools.
- Patch: `evals/gate2/shell/patch.py`.
- Check report: status `warn`, no errors. Two `UNIFORM_EXTRA` warnings, both from built-in shaders:
  `UmbraModule` (`u_energy`, `u_time`) and `BloomGradeModule` (`u_bloom`, `u_exposure`, `u_fringe`,
  `u_grain`, `u_time`). Modules: Umbra, Transform, BloomGrade; 9 passes.
- Contact sheet:

  ![Contact sheet of trial 1](gate2-shell.jpg)

- Scripts written or engine files changed: no scripts, nothing changed under `oblique/`. It wrote a
  temporary `before.py` beside the patch for `compare`, as the guide suggests, and removed it. It
  read the top of `oblique/core/live_api.py` and `oblique/processing/audio_features.py`.
- Verdict: **pass**.

## Trial 2: MCP only

- Date, model and commit: 2026-12-29, Sonnet, `9d6b9a4`.
- How it reached Oblique: only through the MCP server, but with a small command-line MCP client
  written by the session that ran the trial. No native MCP client was available (the `claude`
  command in the container is not signed in). It once opened a saved tool-output file outside its
  folder.
- First attempt: rejected. It added its own module and shader inside its project, which breaks the
  rule that only existing modules are used. The prompt had not said so. Once told, the same agent
  made the patch again from built-in modules and a 2x2 colour image.
- Patch: `evals/gate2/mcp/patch.py` with `amber.ppm`.
- Check report: status `warn`, no errors. Five `UNIFORM_EXTRA` warnings, all from built-in shaders:
  `MediaModule` (`u_img_resolution`), `LevelModule` (`u_time`), `FeedbackModule` (`u_time`),
  `UmbraModule` (`u_energy`, `u_time`) and `BloomGradeModule` (`u_bloom`, `u_exposure`, `u_fringe`,
  `u_grain`, `u_time`). Modules: RotatingCube, Media, Composite, Level, Feedback, Umbra, BloomGrade;
  14 passes.
- Contact sheet:

  ![Contact sheet of trial 2](gate2-mcp.jpg)

- Scripts written or engine files changed: in the final patch, none.
- Verdict: **pass** on the redo, by the rules above. It is weaker than trial 1 to look at: a
  wireframe cube as the kick mark reads as something laid on top of the picture.

## Where the guide or tools fell short

Fixed with this record:

- `check` logged every uniform warning while it collected them, including ones it then dropped as
  false, and the noise cut off the report. It no longer logs what it reports.
- The guide now says that a single frame may show another scene than the sheet, how params classes
  are named, and that correlation does not measure whether a kick is visible.

Still open:

- A single frame can show another scene than the sheet, because `section` and `kick_count` restart
  with the 2 s warm-up.
- Umbra's catalogue picture shows only its blue scene.
- `list_params` shows a computed value as a scale of 1, not as what it computes.
- `describe` does not give the name of the params class.
- No built-in module tints a picture or draws a ring.
- Audio correlation does not follow how visible the kick is.
