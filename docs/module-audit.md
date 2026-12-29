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
| BloomGradeModule | no: ranges are in field metadata, not `param()` (not changed here) | yes | display | no: none | golden only (`ref_nested`) | **no**: the glow is sized from the frame, so it differs by size (mean 9.5 of 255, 59% of pixels on an image). Not changed here, Umbra depends on it | `ref_nested`, catalogue | yes | **no**: says low, draws 6 passes, so high (not changed here) |

## composition

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CompositeModule | param() | yes | linear, passes light; no upper clamp; SCREEN and the other blends are sane above 1 | added | added, with values above 1 | yes | golden added | updated | was medium, now low (one pass) |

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

## utility

| Module | Checklist and param() ranges | value() and frame time | Output tag | Example | Test | Size test | Golden and catalogue | Description and tags | Cost hint |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DebugModule | param() | yes | display | added | added | square edges antialiased | golden added | was inaccurate, updated | low, yes |
| ShadertoyModule | no numbers; uniforms the shader does not use no longer warn | yes | display (it draws whatever the shader does) | added | added | yes, with the catalogue shader; another shader is up to its author | golden added | updated | was medium, now low (one pass) |
| TransformModule | param() | yes | linear, passes light | added | added | zoomed, yes. **Turned hard edges differ in up to 2.5% of pixels** (limit 1.5%), from resampling; no size is in pixels | golden added | updated | low, yes |
