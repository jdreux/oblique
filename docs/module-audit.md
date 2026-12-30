# Module audit

Every registered module against the module bar (Phase 5, package L4). Each folder has one table.

**Cells.** "yes" means it already met the item. Otherwise the cell says what was fixed. "no" means
it does not meet the item, and why.

**Columns.**

- **Checklist and param() ranges:** the checklist in `CLAUDE.md`, and every number declared with `param()`.
- **value() and frame time:** numbers read with `self.value()`; state that carries over is scaled by `dt`.
- **Output tag:** `linear` or `display`, see [colour.md](colour.md). "passes light" marks a module that
  `oblique check` judges by its inputs.
- **Test:** renders it, not blank, uniforms match the shader, and every value changes the picture.
- **Size test:** 480x270 against 960x540 scaled down, within three times the golden tolerance.
- **Golden and catalogue:** a golden frame and an entry in [catalog/](catalog/index.md).
- **Cost hint:** from the pass count in `oblique profile` at 1920x1080: low is one pass, medium two
  to four, high more, or any `rgba32f` pass. Passes of the module's inputs are not counted.

## audio_reactive

Tests and golden frames are in `tests/modules/test_audit_audio_reactive.py`.

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
|---|---|---|---|---|---|---|---|---|---|
| BlueBackNGrayModule | param(); strip_offset may be negative, as the demo sets it | yes | display (grey on white, picked by eye) | added | added | yes: was 43% of pixels off; now one pass, strips and offsets relative to height | yes | fixed | low (was medium) |
| BrokenCirclesModule | no numbers: modulators are operators. Rings are centred left of the frame's middle, left as it is | yes | linear, no shader change | added | added | yes | yes | fixed: rings are not monochrome | low (was medium) |
| CircleEcho | param(); mod_depth and audio_level did nothing, now work; one ring no longer divides by zero | yes | linear: clamp removed | added | added | yes: lines were broken into dots when small; antialiased | yes (ref_audio golden changes too) | fixed | low (was medium) |
| GridSwapModule | param(); grid_size 0 (pass through) is now in range | yes | linear, passes light | added | added | yes | yes | fixed: it takes one texture and no audio | low (was medium) |
| IkedaTestPatternModule | no numbers. Removed an unused debug pass that lacked a uniform | yes | linear, plain light | added | added | yes: the noise is now computed in the one shader, area-averaged when small | yes | fixed | low (was medium) |
| IkedaTinyBarcodeModule | param() | yes | linear, plain light | added | added | yes: was 39% of pixels off; area-averaged below 900 high | yes | fixed | low (was medium) |
| MeshShroudModule | amplitude did nothing, now scales the movement (required, so no default) | yes | linear: gamma step removed | added | added | yes in linear light. On screen, unfinished, clipping where lines cross puts 2.0% of pixels off (limit 1.5%) | yes, shown with amplitude=1 | fixed | low (was high) |
| MITParticlesModule | param(); radius and size are now in pixels of a 900-high frame | fixed: damping per second, same orbit at 30 and 60 fps; new particles start on the ring | linear: tone curve removed | added | added | yes: was blank at 480x270 | yes | fixed: it has no audio input | high |
| PauricSquaresModule | param() | yes | linear, passes light | added | added | yes with a finished input; input is area-averaged per tile. Light above 1 clipped after averaging differs by size | yes | fixed: not animated or audio-reactive | low (was medium) |
| RyojiLines | param(); fade_rate did nothing, now works (default 0.3, the value the shader used); the two analyser params now work | yes | linear: clamp removed | added | added | yes | yes | fixed | low (was medium) |
| SpectralVisualizerModule | param() | yes | linear, plain light | added | added | yes: was 22% of pixels off; area-averaged below 900 high | yes | fixed | low (was medium) |
| UmbraModule | param(); unused uniforms removed; picture unchanged | yes | linear (already) | added | added | yes through `finish()`; unfinished, 2.3% of pixels off (limit 1.5%), left so that its picture does not change | yes | yes | medium |

## effects

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BarrelDistortionModule | param(); `center` had no effect, now moves the centre | yes | linear, passes light | added | added | yes | golden added | yes | low, yes |
| BlurModule | param(); `blur_amount` had no effect, now the radius at 900 px high; `kernel_size` is the sample count, 0 (new default) picks it; unused `u_time` removed | yes | linear, passes light; filters linearly | added | added | yes (was in raw pixels) | golden added, catalogue shows `blur_amount=20` | updated | medium, yes (now two passes) |
| FeedbackModule | param(); unused `u_time` removed | strength and direction are now per 1/60 s of `dt`; trails reach true black | linear, passes light; no clamp on light above 1 | added | added, with 30 against 60 fps and black | yes | golden added | updated | low, yes |
| LevelModule | param(), also `invert`; unused `u_time` removed | yes | linear, passes light; upper clamp removed | added | added | yes | golden added | updated | low, yes |
| PolkaDotsModule | param(); `input_texture` had no effect, the dots are now drawn over it; unused `u_time` removed | yes | display (colours picked by eye) | added | added | dot edges were aliased by size: at least 1.5 px soft, colour fades with alpha | golden added | updated | low, yes |
| BloomModule | yes | yes | linear | yes | yes (L1) | yes (L1) | `ref_finish`, catalogue | yes | high, yes |
| GradeModule | yes | yes | display | yes | yes (L1) | yes (L1) | `ref_finish`, catalogue | yes | low, yes |
| BloomGradeModule | yes: ranges moved to `param()` | yes | display | added | golden only (`ref_nested`) | **no**: the glow is sized from the frame, so it differs by size (59% of pixels on an image). Left so, as Umbra's look depends on it; use `finish()` in new patches | `ref_nested`, catalogue | yes | high (six passes, was low) |
| ReliefModule | param() | yes | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | medium |
| WaterModule | param() | yes, waves by `phase()` | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |
| FrontsModule | param() | yes | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |
| TearModule | param() | yes | linear, passes light | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |

## composition

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CompositeModule | param() | yes | linear, passes light; no upper clamp; SCREEN and the other blends are sane above 1 | added | added, with values above 1 | yes | golden added | updated | was medium, now low (one pass) |
| MatteModule | param() | yes | linear, passes light | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |
| FramingModule | param() | yes | linear, passes light | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |

## core

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MediaModule | no numbers; unused `u_img_resolution` removed; PRESERVE, COVER and FILL stretched or cropped wrongly, now fixed | yes | linear: the sRGB image is decoded, so `finish()` gives it back | added | added, with the aspect modes | yes | golden added | updated | low, yes |
| VisualNoiseModule | param(); `intensity` had no effect; `noise_size` "medium" and "large" drew moire, now square grains of 270, 135 and 45 to the frame height | yes | linear (plain light, no shader clamp or gamma) | added | added | yes (was in raw pixels) | golden added | yes | low, yes |

## generative

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CalabiYau | param() | yes | linear (plain light, no clamp of light or gamma) | added | added | grid lines antialiased | golden added, `ref_generative` | updated | was medium, now low (one pass, but a heavy one) |
| RotatingCube | param() | yes | linear: the clamps on edge and glow light are removed | added | added | edge width was in raw pixels, now at 900 px high | golden added | updated: it is a tesseract | low, yes (one pass, but a heavy one) |
| StrokesModule | param() | yes | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |
| FieldModule | param() | yes, changes by `phase()` | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | low |
| GrowthModule | param() | yes, steps by `dt` | linear | yes | yes (`test_blocks.py`) | yes | catalogue | yes | high (one `rgba32f` pass per step) |

## utility

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DebugModule | param() | yes | display | added | added | square edges antialiased | golden added | was inaccurate, updated | low, yes |
| ShadertoyModule | no numbers; uniforms the shader does not use no longer warn | yes | display (it draws whatever the shader does) | added | added | yes, with the catalogue shader; another shader is up to its author | golden added | updated | was medium, now low (one pass) |
| TransformModule | param(); black outside its input (`outside`), where it used to smear the last pixels | yes | linear, passes light | added | added | zoomed, yes. **Turned hard edges differ in up to 2.5% of pixels** (limit 1.5%), from resampling; no size is in pixels | golden added | updated | low, yes |

## experimental

Moved here from `audio_reactive`, which still re-exports it. `oblique list-modules` shows it with `--all`.

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
|---|---|---|---|---|---|---|---|---|---|
| ProtoplasmModule | no numbers | yes | display, as it was | added | uniforms and golden only | **no**: 7% of pixels off. Its noise detail is finer than a pixel; supersampling fixes it but costs about 5 s a frame at 480x270 on llvmpipe | yes | fixed: it has no audio input | medium (two passes, was high) |
