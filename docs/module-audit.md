# Module audit

One row per module, one column per item of the module bar (rework plan, Phase 5), plus whether the
description and tags are accurate and whether the cost hint was measured.

## Legend

- **yes**: meets the item. A note says what was changed to get there, or what is left.
- **Checklist and param() ranges**: the checklist in `CLAUDE.md`, with a range and a doc on every
  number.
- **value() and frame time**: numbers read through `self.value()`, state advanced by the frame's `dt`.
- **Size test**: 480x270 and 960x540 scaled down agree within three times the golden tolerance.
- **Cost hint**: from the pass count in `oblique profile` at 1080p: low for one pass, medium for two
  to four, high for more or for any `rgba32f` pass. The source feeding a texture input is not counted.
  A pass count says nothing about long loops in one shader: see the times in the catalogue.

## audio_reactive

Tests and golden frames are in `tests/modules/test_audit_audio_reactive.py`.

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
|---|---|---|---|---|---|---|---|---|---|
| BlueBackNGrayModule | param(); strip_offset may be negative, as the demo sets it | yes | display (grey on white, picked by eye) | added | added | yes: was 43% of pixels off; now one pass, strips and offsets relative to height | yes | fixed | low (was medium) |
| BrokenCirclesModule | no numbers: modulators are operators. Rings are centred left of the frame's middle, left as it is | yes | linear, no shader change | added | added | yes | yes | fixed: rings are not monochrome | low (was medium) |
| CircleEcho | param(); mod_depth and audio_level did nothing, now work; one ring no longer divides by zero | yes | linear: clamp removed | added | added | yes: lines were broken into dots when small; antialiased | yes (ref_audio golden changes too) | fixed | low (was medium) |
| GridSwapModule | param(); grid_size 0 (pass through) is now in range | yes | display: passes its input on | added | added | yes | yes | fixed: it takes one texture and no audio | low (was medium) |
| IkedaTestPatternModule | no numbers. Removed an unused debug pass that lacked a uniform | yes | linear, plain light | added | added | yes: the noise is now computed in the one shader, area-averaged when small | yes | fixed | low (was medium) |
| IkedaTinyBarcodeModule | param() | yes | linear, plain light | added | added | yes: was 39% of pixels off; area-averaged below 900 high | yes | fixed | low (was medium) |
| MeshShroudModule | amplitude did nothing, now scales the movement (required, so no default) | yes | linear: gamma step removed | added | added | yes in linear light. On screen, unfinished, clipping where lines cross puts 2.0% of pixels off (limit 1.5%) | yes, shown with amplitude=1 | fixed | low (was high) |
| MITParticlesModule | param(); radius and size are now in pixels of a 900-high frame | fixed: damping per second, same orbit at 30 and 60 fps; new particles start on the ring | linear: tone curve removed | added | added | yes: was blank at 480x270 | yes | fixed: it has no audio input | high |
| PauricSquaresModule | param() | yes | display: passes its input on | added | added | yes with a finished input; input is area-averaged per tile. Light above 1 clipped after averaging differs by size | yes | fixed: not animated or audio-reactive | low (was medium) |
| ProtoplasmModule | **not at the bar** | yes | display, not changed | **none** | uniforms and golden only | **no**: 7% of pixels off. Its noise detail is finer than a pixel; supersampling fixes it but costs about 5 s a frame at 480x270 on llvmpipe | golden only; catalogue unchanged | **says audio-reactive; it has no audio input** | **high, two passes: medium by the rule** |
| RyojiLines | param(); fade_rate did nothing, now works (default 0.3, the value the shader used); the two analyser params now work | yes | linear: clamp removed | added | added | yes | yes | fixed | low (was medium) |
| SpectralVisualizerModule | param() | yes | linear, plain light | added | added | yes: was 22% of pixels off; area-averaged below 900 high | yes | fixed | low (was medium) |
| UmbraModule | param(); unused uniforms removed; picture unchanged | yes | linear (already) | added | added | yes through `finish()`; unfinished, 2.3% of pixels off (limit 1.5%), left so that its picture does not change | yes | yes | medium |
