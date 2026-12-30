# Colour

Modules pass light to each other. One finishing step at the end turns it into a picture.

- A module's RGB is **linear light**. It may exceed 1: that is what makes something glow.
- Alpha is coverage.
- No module applies gamma.
- The last module of a patch is a finishing module, which outputs display-ready sRGB.

## Tags

`@oblique_module(..., output="linear")` says a module follows the rules above. `output="display"`
(the default) says it draws a finished picture. `oblique describe` and the catalogue show the tag.

A module that only moves, filters or combines its inputs (transform, blur, feedback, level,
composite) is tagged `linear` and also sets `passes_light = True`: it neither clamps nor applies
gamma, so `oblique check` judges it by what feeds it. A mix of `linear` and `display` inputs counts
as `display`. Modules still tagged `display` draw a finished picture.

## Finishing

```python
picture = source.finish()                        # bloom, then grade
picture = source.finish(exposure=0.5)            # any value of GradeModule
picture = source.to(BloomModule, threshold=1.0).to(GradeModule, tonemap="reinhard")
```

- `BloomModule`: linear in and out. Glow around light above `threshold`.
- `GradeModule`: linear in, sRGB out. Exposure (in stops), contrast, saturation, tone map, fringe,
  vignette, grain and dither. Exact black stays black.
- `BloomGradeModule`: both in one, with the values Umbra was made with. Its `exposure` is a plain
  gain (0 is blackout) and it encodes with a 2.2 gamma, not the sRGB curve.

`finish()` names the two modules `bloom` and `grade`, so their keys are `bloom.intensity`,
`grade.exposure` and so on.

`oblique check` warns with `NOT_FINISHED` when the last module is `linear`, and with
`DOUBLE_FINISH` when a registered `display` module feeds `BloomModule`, `GradeModule` or
`BloomGradeModule`. A module without `@oblique_module` raises neither.

A picture of hard black and white has no use for this step: the tone map brings white down to grey, and bloom and
grain soften edges. Draw it in one module that outputs display-ready values, tag it `display`, and return it as it is.
See `projects/precise/`.

## In shaders

`oblique/shaders/colour.glsl` has `srgb_to_linear`, `linear_to_srgb`, `luma` and `tonemap_aces`.
Include it by a path relative to your shader, for example from `oblique/modules/<category>/shaders/`:

```glsl
#include "../../../shaders/colour.glsl"
```

A module that reads an image or writes colours picked by eye converts them with `srgb_to_linear`
before it outputs them.
