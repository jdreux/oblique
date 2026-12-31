# Module catalogue

Written by `oblique catalog`; do not edit. Modules with a texture input are shown before and after on a test card, the others at 1, 3 and 5 seconds of `test:groove`. Times are per frame at 480x270 on the machine that built this, so compare them with each other only.

## BandLines

![BandLines](BandLines.png)

Soft vertical columns of light, one per FFT band, with waves running down them.

- audio_reactive; cost low, 60.0 ms per frame
- Tags: minimal, audio-reactive, frequency-split, rhythmic, monochrome
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| num_bands | 512 | 1 to 512 | Number of FFT bands drawn. |
| fade_rate | 0.3 | 0 to 0.99 | Height, from the bottom of its cycle, at which a line starts to fade. |
| band_levels_processor |  |  | FFT processor supplying band amplitudes, if not given to the module. |
| spectral_centroid_processor |  |  | Spectral centroid that sets the speed, if not given to the module. |

```python
lines = BandLines(
    BandLinesParams(width=width, height=height, num_bands=128),
    FFTBands(audio, num_bands=512),
    SpectralCentroid(audio),
)
```

## BarrelDistortionModule

![BarrelDistortionModule](BarrelDistortionModule.png)

Applies barrel or pincushion distortion to texture UV coordinates.

- effects; cost low, 5.0 ms per frame
- Tags: distortion, transform, geometric
- Inputs: input_texture; output linear
- Shown with: strength=0.5

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| strength | 0.1 | -1 to 1 | Distortion strength (positive=barrel, negative=pincushion). |
| center | (0.5, 0.5) | 0 to 1 | Normalized UV center point of distortion. |

```python
source.to(BarrelDistortionModule, strength=0.2)
```

## BitsModule

![BitsModule](BitsModule.png)

Writes a picture out in binary: each column is a number, each row one of its bits, mirrored about a middle line. Smooth slopes become clean bars.

- effects; cost low, 22.4 ms per frame
- Tags: data, precise, barcode, monochrome, geometric
- Inputs: input_texture; output display
- Shown with: strips=8, depth=6

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| depth | 12 | 1 to 16 | Rows of bits, from the coarsest by the middle to the finest. |
| strips | 1 | 1 to 64 | How many times the rows are repeated down the frame, each reading its own line. |
| column | 1 | 1 to 240 | Width of a number, in pixels of a frame 1080 high. |
| taper | 0.88 | 0.3 to 1 | Height of a row over that of its inner neighbour. |
| gap | 2.0 | 0 to 40 | Black between rows, in pixels of a frame 1080 high. |
| gain | 1.0 | 0 to 8 | Brightness that is written for the same picture. |
| signed | False | 0 to 1 | Read what is darker than black too, and give the sign the inner row. For a waveform. |

```python
waveform.to(BitsModule, signed=True)  # or any picture: source.to(BitsModule, depth=6, strips=8)
```

## BloomGradeModule

![BloomGradeModule](BloomGradeModule.png)

Finishing pass with wide bloom, lens fringing, filmic tone map, vignette and grain.

- effects; cost high, 16.1 ms per frame
- Tags: bloom, color-grade, clean
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| exposure | 1.0 | 0 to 4 | Gain before tone mapping. 0 is blackout. |
| bloom | 0.6 | 0 to 2 | Strength of the glow. |
| fringe | 0.35 | 0 to 2 | Colour fringing towards the edges. |
| grain | 0.5 | 0 to 2 | Film grain. Also hides banding on projectors. |

```python
source.to(BloomGradeModule, bloom=0.8, exposure=1.1)  # new patches: source.finish()
```

## BloomModule

![BloomModule](BloomModule.png)

Soft glow around bright parts, in linear light. Follow it with GradeModule, or use finish().

- effects; cost high, 19.7 ms per frame
- Tags: bloom, glow, clean
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| threshold | 0.5 | 0 to 8 | Light below this does not glow. The edge is soft. |
| intensity | 0.6 | 0 to 4 | Strength of the glow. |
| radius | 0.5 | 0 to 1 | Share of the glow that reaches far, from tight to wide. |
| levels | 5 | 1 to 6 | Sizes of glow. Each one more doubles the reach. |

```python
source.to(BloomModule, threshold=1.0, intensity=0.8).to(GradeModule)  # or source.finish()
```

## BlueBackNGrayModule

![BlueBackNGrayModule](BlueBackNGrayModule.png)

Thin grey rings on white, cut into shifted vertical strips.

- audio_reactive; cost low, 5.3 ms per frame
- Tags: geometric, audio-reactive, minimal, monochrome
- Inputs: audio_level; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| n_circles | 32 | 1 to 64 | Number of concentric circles in the source pass. |
| mod_depth | 0.6 | 0 to 1 | How far audio_level widens the rings. |
| strip_offset | 3.0 | -200 to 200 | Vertical shift of the strips, in pixels of a frame 900 high. |

```python
rings = BlueBackNGrayModule(
    BlueBackNGrayParams(width=width, height=height, audio_level=NormalizedAmplitudeOperator(audio))
)
```

## BlurModule

![BlurModule](BlurModule.png)

Gaussian blur, the same at any size. Light above 1 is kept.

- effects; cost medium, 19.1 ms per frame
- Tags: blur, muted, organic
- Inputs: input_texture; output linear
- Shown with: blur_amount=20.0

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| blur_amount | 2.5 | 0 to 128 px | How far the blur reaches, in pixels of a 900 px high frame. |
| kernel_size | 0 | 0 to 64 | Samples across the blur. 0 takes as many as it needs; a few show stepped copies. |

```python
source.to(BlurModule, blur_amount=12.0)
```

## CalabiYau

![CalabiYau](CalabiYau.png)

Turning wireframe of a lobed Calabi-Yau-like surface; amplitude, bass and centroid drive it.

- generative; cost low, 16.8 ms per frame
- Tags: geometric, 3d, raymarching, wireframe, audio-reactive, organic
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| speed | 0.6 | 0 to 3 | Rotation speed. |
| n_folds | 5.0 | 3 to 8 | Number of CY lobes. |
| scale | 0.4 | 0.1 to 1 | Surface radius. |
| fold_depth | 0.22 | 0 to 0.4 | Depth of surface folds. |
| amplitude | 0.0 | 0 to 1 | Audio amplitude. |
| bass | 0.0 | 0 to 1 | Low-frequency energy. |
| centroid | 0.0 | 0 to 1 | Spectral centroid. |

```python
CalabiYau(CalabiYauParams(width=width, height=height, scale=0.6)).finish()
```

## CompositeModule

![CompositeModule](CompositeModule.png)

Blends two pictures: add, screen, multiply, alpha-over and more. Light above 1 is kept.

- composition; cost low, 4.9 ms per frame
- Tags: composite, clean, transform
- Inputs: top_texture, bottom_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| operation | ADD | add, average, multiply, screen, overlay, difference, subtract, hardlight, colorburn, colordodge, hue, color, reflect, glow, pinlight, exclusion, negation, linearburn, lineardodge, linearlight, vividlight, hardmix, darken, lighten, passthrough_top, passthrough_bottom, atop, light | Blend/composite operation used to combine top and bottom textures. |
| mix | 1.0 | 0 to 1 | Blend amount. 0.0=bottom only, 1.0=full blend |

```python
top.mix(bottom, amount=0.5, op=CompositeOp.SCREEN)
```

## DebugModule

![DebugModule](DebugModule.png)

Test pattern: a grid of coloured squares that moves with number.

- utility; cost low, 2.6 ms per frame
- Tags: test-pattern, colorful, static
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| number | 0.0 | -1e+06 to 1e+06 | Numeric value exposed to the debug shader for inspection. |

```python
DebugModule(DebugParams(width=width, height=height, number=t))
```

## DisplaceModule

![DisplaceModule](DisplaceModule.png)

Warps its input by drifting noise, by a map texture or by ripples. Edges are mirrored.

- effects; cost low, 10.0 ms per frame
- Tags: warp, distortion, fluid
- Inputs: input_texture, map_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| mode | noise | noise, map, radial | What shifts the picture. |
| amount | 0.025 | -0.5 to 0.5 | Largest shift, as a share of the frame height. |
| scale | 2.0 | 0.1 to 40 | Noise swirls or ripples per frame height. |
| speed | 0.2 | -4 to 4 | How fast noise and ripples move. |

```python
source.to(DisplaceModule, mode="radial", amount=0.02, scale=8.0).finish()
```

## EchoModule

![EchoModule](EchoModule.png)

Shows delayed copies of its input, each dimmer and optionally zoomed, turned and recoloured.

- effects; cost medium, 8.3 ms per frame
- Tags: echo, trails, rhythmic, feedback
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| taps | 4 | 2 to 8 | Copies, counting the undelayed one. |
| interval | 0.25 | 0.02 to 1 s | Delay between one copy and the next. |
| decay | 0.6 | 0 to 1 | Brightness of each copy relative to the one before. |
| zoom | 1.0 | 0.5 to 2 | Size of each copy relative to the one before. |
| rotate | 0.0 | -180 to 180 deg | Turn of each copy, anticlockwise. |
| hue_shift | 0.0 | -1 to 1 | Turn of the colour of each copy. 1 is a full circle. |
| sim_scale | 0.5 | 0.25 to 1 | Height of the 64 stored copies, at most this share of 1080 rows. Limits memory. |

```python
source.to(EchoModule, taps=4, interval=0.25, zoom=1.08).finish()
```

## FeedbackModule

![FeedbackModule](FeedbackModule.png)

Trails: each frame is added to what is left of the ones before. Fades at the same rate at any fps.

- effects; cost low, 4.8 ms per frame
- Tags: feedback, trails, evolving
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| feedback_strength | 0.97 | 0 to 1 | Share of the trail left after 1/60 s. 1 never fades. |
| direction | (0.0, 0.0) | -1 to 1 | Drift of the trail per 1/60 s, in frame widths and heights. |

```python
source.to(FeedbackModule, feedback_strength=0.92, direction=(0.0, 0.002))
```

## FieldModule

![FieldModule](FieldModule.png)

Clouds, branching veins or packed grains, from mist to hard islands: material, matte or map.

- generative; cost low, 4.9 ms per frame
- Tags: texture, organic, generator, evolving
- Inputs: none; output linear
- Shown with: kind=vein, warp=0.4

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| kind | cloud | cloud, vein, grain | cloud: soft billows. vein: thin bright ridges that branch. grain: packed round cells. |
| scale | 3.0 | 0.2 to 60 | Large forms per frame height. |
| detail | 5.0 | 1 to 8 | Layers of ever finer forms. Fractions fade the last one in. |
| rough | 0.5 | 0 to 1 | Strength of the finer forms. |
| stretch | 1.0 | 1 to 40 | How much longer than wide the forms are: strata, brushed metal, rain. |
| angle | 0.0 | -360 to 360 deg | Direction of the stretch, anticlockwise. |
| warp | 0.0 | 0 to 2 | How far the field folds into itself, like smoke or marble. |
| level | 0.5 | 0 to 1 | How much of the frame is filled: low leaves islands in black. |
| contrast | 1.0 | 0.1 to 10 | From soft gradients to hard-edged islands. |
| speed | 0.1 | -4 to 4 | How fast the forms change in place. |
| drift | (0.0, 0.0) | -4 to 4 | Where the field has moved to, right and up, in frame heights. |
| intensity | 1.0 | 0 to 8 | Brightness in linear light. |

```python
FieldModule(FieldParams(width=width, height=height, kind="vein", warp=0.6)).to(ReliefModule).finish()
```

## FiguresModule

![FiguresModule](FiguresModule.png)

Prints a picture as a table of two-digit figures that can be read, one number to a cell. Bright cells are printed in reverse.

- effects; cost medium, 31.1 ms per frame
- Tags: data, precise, grid, monochrome, text
- Inputs: input_texture; output display
- Shown with: cell=(40.0, 28.0)

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| cell | (20.0, 14.0) | 10 to 400 | Width and height of a cell, in pixels of a frame 1080 high. A figure fits from 10 by 7 on. |
| gain | 1.0 | 0 to 8 | Number that is printed for the same brightness. |
| floor | 0.08 | 0 to 1 | Below this a cell holds only a dot. Below black, nothing. |
| reverse | 0.75 | 0 to 1.01 | From here on a figure is printed black on white. |
| depth | 1.0 | 0 to 1 | How much greyer low numbers are. 0 prints all in white. |

```python
history.to(FiguresModule)  # or any picture: source.to(FiguresModule, gain=1.5)
```

## FlowFieldModule

![FlowFieldModule](FlowFieldModule.png)

Carries the source's light along a swirling flow, leaving fine silky trails. Linear; use finish().

- effects; cost medium, 67.5 ms per frame
- Tags: flow, trails, fluid, evolving
- Inputs: source, velocity; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| flow | 1.0 | 0 to 8 | Speed of the flow. 0 holds the dye still. |
| curl_scale | 1.0 | 0.25 to 4 | Size of the curl noise's swirls; higher is smaller. |
| decay | 0.7 | 0 to 10 1/s | Rate at which trails fade. |
| inject | 8.0 | 0 to 60 1/s | Rate at which dye takes up the source. It never piles up. |
| sim_scale | 0.6 | 0.25 to 1 | Height of the dye buffer as a share of 900 rows. Smaller is softer and cheaper. |

```python
source.to(FlowFieldModule, flow=1.0, decay=0.9).finish()
```

## FramingModule

![FramingModule](FramingModule.png)

Frames its input like a camera: what to look at, where it sits, how close. Black outside.

- composition; cost low, 6.6 ms per frame
- Tags: transform, camera, clean
- Inputs: input_texture; output linear
- Shown with: zoom=1.8, look_at=(0.2, 0.1), place=(-0.3, 0.0), angle=15.0

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| look_at | (0.0, 0.0) | -2 to 2 | The place in the input that the camera holds on to. |
| place | (0.0, 0.0) | -2 to 2 | Where that place appears in the frame. Off the middle leaves tension. |
| zoom | 1.0 | 0.05 to 16 | Above 1 is closer, below 1 further away. |
| angle | 0.0 | -360 to 360 deg | Turn of the picture, anticlockwise. |
| detail | 1.0 | 1 to 3 | Draws the input this many times larger, so it stays fine when zoomed in. Costs its square; keep it fixed. |

```python
source.to(FramingModule, look_at=(0.2, 0.1), place=(-0.4, 0.0), zoom=lambda: 1.5 + 0.1 * features.kick)
```

## FrontsModule

![FrontsModule](FrontsModule.png)

Fronts of light that set out on each hit, spread, and show the input only where they pass.

- effects; cost low, 5.9 ms per frame
- Tags: rhythmic, audio-reactive, reveal, waves
- Inputs: input_texture, distance_texture; output linear
- Shown with: ages=[0.1, 0.45], rest=0.05, intensity=3.0

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| ages | <factory> |  | Seconds since each front set out, at most 8, such as `lambda: score.kicks`. |
| center | (0.0, 0.0) | -2 to 2 | Where they set out, right and up from the middle, in frame heights. |
| speed | 0.9 | 0 to 10 1/s | Frame heights a front travels in a second. |
| width_px | 14.0 | 0.5 to 400 px | Thickness of a front, on a frame 900 high. |
| tail | 0.12 | 0 to 2 | How far light lingers behind it, in frame heights. |
| fade | 1.2 | 0 to 10 1/s | Rate at which a front dies as it travels. |
| rest | 0.0 | 0 to 1 | Share of the input that shows without a front. |
| intensity | 1.0 | 0 to 8 | Brightness of a new front in linear light. |

```python
score = Score(features)
stone.to(FrontsModule, ages=lambda: score.kicks, tail=0.3, rest=0.03).finish()
```

## GradeModule

![GradeModule](GradeModule.png)

Finishing step: exposure, contrast, tone map, lens effects and dither, from linear light to sRGB.

- effects; cost low, 4.9 ms per frame
- Tags: color-grade, tonemap, clean
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| exposure | 0.0 | -8 to 8 stops | Brightness before the tone map. |
| contrast | 1.0 | 0.25 to 3 | Contrast around mid grey. Black stays black. |
| saturation | 1.0 | 0 to 2 | Colour strength. 0 is grey. |
| tonemap | aces | aces, reinhard, none | How light above 1 is brought into range: filmic, plain roll-off, or cut off. |
| fringe | 0.15 | 0 to 2 | Colour fringing towards the edges. |
| vignette | 0.35 | 0 to 1 | How much the corners darken. |
| grain | 0.2 | 0 to 2 | Film grain in the lit parts. |
| dither | True | 0 to 1 | Noise of one 8-bit step, which prevents banding. |

```python
source.finish(exposure=0.5, saturation=0.9)  # or .to(GradeModule, tonemap="reinhard")
```

## GridSwapModule

![GridSwapModule](GridSwapModule.png)

Cuts its input into a grid and swaps cells around on a timer.

- audio_reactive; cost low, 7.3 ms per frame
- Tags: geometric, fragmented, rhythmic
- Inputs: swapped_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| grid_size | 8 | 0 to 64 | Number of cells per axis in the swap grid. 0 passes the input through. |
| swap_frequency | 1.0 | 0 to 20 | Swap cadence in Hz. |
| swap_phase | 0.0 | 0 to 6.2832 | Phase offset applied to swap timing. |
| num_swaps | 8 | 1 to 64 | Number of swap pairs applied each frame. |

```python
swapped = source.to(GridSwapModule, grid_size=8, swap_frequency=2.0)
```

## GrowthModule

![GrowthModule](GrowthModule.png)

Tissue that divides, folds, heals or starves by one chemical rule, planted and cut by pictures.

- generative; cost high, 108.5 ms per frame
- Tags: organic, growth, evolving, generator
- Inputs: seed_texture, wound_texture; output linear
- Shown with: speed=30.0, rows=180

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| rule | dividing | dividing, folds, healing, pores, starving | dividing: cells that split. folds: a maze. healing: closes fast. pores: a skin with holes. starving: dies away. A change of rule spreads over a second or so. |
| speed | 14.0 | 0 to 40 | Steps of the reaction in a sixtieth of a second. |
| rows | 360 | 90 to 1080 | Rows it is computed on. A cell is about 12 across, so this sets how fine it is. |
| young | 0.0 | 0 to 1 | 0 shows the tissue, 1 only where it is growing. |
| intensity | 1.0 | 0 to 8 | Brightness in linear light. |

```python
GrowthModule(GrowthParams(width=width, height=height, rule="folds", seed_texture=ring)).to(ReliefModule, ground=0.0).finish()
```

## HistoryModule

![HistoryModule](HistoryModule.png)

Writes a list of numbers as a row of grey cells, row under row, and begins again at the top. With a spectrum it is a spectrogram that does not scroll.

- generative; cost low, 4.6 ms per frame
- Tags: data, precise, grid, monochrome, audio-reactive
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| levels |  |  | The numbers of a row, from 0 to 1, such as lambda: features.spectrum. As many as you like. |
| cell | (20.0, 14.0) | 2 to 400 | Width and height of a number, in pixels of a frame 1080 high. |
| rate | 15.0 | 0 to 120 Hz | Rows written in a second. |
| gain | 1.0 | 0 to 8 | Level that is written for the same number. |

```python
HistoryModule(HistoryParams(width=width, height=height, levels=lambda: features.spectrum)).to(FiguresModule)
```

## LevelModule

![LevelModule](LevelModule.png)

Black level, contrast, brightness, gamma, invert and opacity. Light above 1 is kept.

- effects; cost low, 5.0 ms per frame
- Tags: clean, composite, transform
- Inputs: parent_module; output linear
- Shown with: contrast=1.8, gamma=0.6

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| invert | False | 0 to 1 | Invert the colours, after the other adjustments. |
| black_level | 0.0 | 0 to 1 | Luminance threshold below which pixels are clamped to black. |
| brightness | 0.0 | -1 to 1 | Linear RGB offset added after contrast. |
| gamma | 1.0 | 0.1 to 4 | Gamma correction factor (1.0 leaves gamma unchanged). |
| contrast | 1.0 | 0 to 4 | Contrast multiplier around mid-gray. |
| opacity | 1.0 | 0 to 1 | Final alpha multiplier. |

```python
source.to(LevelModule, contrast=1.4, black_level=0.02)
```

## MatteModule

![MatteModule](MatteModule.png)

Shows the input where a matte is bright and another picture, or black, where it is dark, with an optional line of light along the cut.

- composition; cost low, 6.6 ms per frame
- Tags: composite, mask, clean
- Inputs: input_texture, matte_texture, under_texture; output linear
- Shown with: level=0.4, edge=1.5

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| level | 0.5 | 0 to 1 | Brightness, as the eye sees it, at which the matte opens. Move it to wipe. |
| feather | 0.05 | 0 to 1 | Width of the crossing, in brightness. 0 is a clean cut. |
| invert | False | 0 to 1 | Show the picture where the matte is dark instead. |
| amount | 1.0 | 0 to 1 | 0 shows only what is under, 1 the whole effect. |
| edge | 0.0 | 0 to 8 | Light along the cut, like a membrane or a burning edge. |
| edge_px | 3.0 | 0.5 to 60 px | Width of that light on a frame 900 high. |

```python
lit.to(MatteModule, matte_texture=cloud, under_texture=lines, level=lambda: 1 - features.energy).finish()
```

## MediaModule

![MediaModule](MediaModule.png)

An image file as linear light, fitted to the frame. End the chain with finish().

- core; cost low, 3.6 ms per frame
- Tags: image, static, clean, composite
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| file_path |  |  | Path to the image file to load as a texture. |
| aspect_mode | PRESERVE | stretch, preserve, cover, fill | How the source image is fit into the output frame. |

```python
MediaModule(MediaParams(width=width, height=height, file_path="logo.png")).finish()
```

## MeshShroudModule

![MeshShroudModule](MeshShroudModule.png)

Sixty-four fine white lines stacked into a rippling ribbon that follows FFT bands.

- audio_reactive; cost low, 11.9 ms per frame
- Tags: audio-reactive, flowing, dense, evolving, monochrome
- Inputs: fft_bands; output linear
- Shown with: amplitude=1.0

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| amplitude |  | 0 to 4 | How far the lines move. 1 is normal, 0 lays them flat. |

```python
shroud = MeshShroudModule(
    MeshShroudParams(width=width, height=height, amplitude=1.0, fft_bands=FFTBands(audio, num_bands=64))
)
```

## NoiseBarsModule

![NoiseBarsModule](NoiseBarsModule.png)

Rows of black and white bars that open, close and join at random.

- audio_reactive; cost low, 4.0 ms per frame
- Tags: geometric, minimal, fragmented, monochrome
- Inputs: none; output linear

```python
pattern = NoiseBarsModule(NoiseBarsParams(width=width, height=height))
```

## PaletteModule

![PaletteModule](PaletteModule.png)

Colours the input by its brightness through a palette (ember, ultraviolet, bone, ice, mono or your colours), keeping how bright each pixel is.

- effects; cost low, 4.9 ms per frame
- Tags: color-grade, palette, clean
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| palette | ember | ember, ultraviolet, bone, ice, mono | A name, or a list of 2 to 5 colours from shadows to highlights, each "#rrggbb" or (r, g, b) from 0 to 1, as seen on screen. |
| shift | 0.0 | -2 to 2 | Moves along the palette, turning back at its ends; 2 is a full round trip. |
| contrast | 1.0 | 0 to 4 | How far apart in the palette dark and bright are. Brightness itself does not change. |
| mix | 1.0 | 0 to 1 | 0 is the input, 1 the coloured picture. |

```python
source.to(PaletteModule, palette="ice").finish()  # or palette=["#140022", "#ff3d00", "#fff1dd"]
```

## PolkaDotsModule

![PolkaDotsModule](PolkaDotsModule.png)

A grid of polka dots in 55 colours, on a transparent background or over the input.

- effects; cost low, 3.1 ms per frame
- Tags: geometric, pattern, colorful, overlay
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| grid_cols | 12 | 2 to 64 | Number of dot columns. |
| grid_rows | 8 | 2 to 64 | Number of dot rows. |
| dot_radius | 0.35 | 0.05 to 0.5 | Dot radius relative to cell size. |
| hue_shift | 0.0 | 0 to 1 | Rotate the entire color palette. |
| saturation | 1.0 | 0 to 2 | Saturation multiplier for dot colors. |
| brightness | 1.0 | 0 to 2 | Brightness multiplier for dot colors. |
| edge_softness | 0.02 | 0 to 0.2 | Anti-aliasing softness at dot edges. |

```python
PolkaDotsModule(PolkaDotsParams(width=width, height=height, grid_cols=16, grid_rows=9))
```

## RatioModule

![RatioModule](RatioModule.png)

Whole-number sums, (x² + shear·y²)·n modulo 15360, lit where the remainder is small. Near a simple fraction they fall into bars, lattices and rings. It also prints a picture as such a raster.

- generative; cost low, 19.2 ms per frame
- Tags: data, precise, barcode, monochrome, geometric, pattern
- Inputs: input_texture; output display
- Shown with: share=1.0, cell=(4.0, 4.0), gap=(0.0, 0.0), offset=9

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| fraction | (1.0, 3.0) | 0 to 64 | Whole numbers. 1/3 gives rings, 2/5 stripes. Take another at each kick. |
| offset | 1 | -7680 to 7680 | Steps away from that fraction, which open the pattern out. |
| cell | (4.0, 4.0) | 1 to 4096 | Width and height of a cell, in pixels of a frame 1080 high. |
| gap | (1.0, 1.0) | 0 to 400 | Black at the right and upper side of a cell, in the same pixels. |
| shear | 1 | -16 to 16 | What the rows add. 1 closes rings, 0 draws upright bars only. |
| share | 0.3 | 0 to 4 | Share of the sums that are lit. For a picture, 1 or more. |
| center | (0.0, 0.0) | -2 to 2 | Where the sums begin, right and up from the middle, in frame heights. |
| raw | False | 0 to 1 | Show the remainders themselves, from black to white, for BitsModule or FiguresModule. |

```python
RatioModule(RatioParams(width=width, height=height, cell=(2, 90), gap=(0, 2), offset=lambda: 7 * features.hat_count))  # or source.to(RatioModule, share=1.0)
```

## ReadoutModule

![ReadoutModule](ReadoutModule.png)

At each hit finds the cell of a picture that just lit up, crosses it with hairlines over the whole frame, and shows its number large.

- effects; cost low, 11.1 ms per frame
- Tags: data, precise, rhythmic, accent, text
- Inputs: input_texture, values_texture; output display
- Shown with: hits=1, rise=0.0, line=4

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| hits | 0 | 0 to 100000 | Looks again each time this changes. Bind it to `kick_count`. Nothing shows at 0. |
| find | change |  | change: the brightest cell of those that just got brighter. bright: of all. |
| rise | 0.07 | 0 to 1 s | How long after a hit it goes on looking for a brighter cell. |
| cell | (20.0, 14.0) | 4 to 400 | Width and height of a cell, in pixels of a frame 1080 high. |
| size | 40 | 0 to 200 | Dot of the large figures, in the same pixels. 0 leaves them out. |
| place | (0.4, 0.2) | -2 to 2 | Where the large figures stand, right and up from the middle, in frame heights. |
| invert | False | 0 to 1 | Large figures in black on white. Keep them small then. |
| line | 2 | 0 to 40 | Width of the hairlines, in pixels of a frame 1080 high. 0 is none. |
| color | #ffffff |  | Colour of the hairlines, as #rrggbb. |
| show | True | 0 to 1 | Off leaves the picture alone, such as while the drums rest. |

```python
history.to(FiguresModule).to(ReadoutModule, values_texture=history, hits=lambda: features.kick_count)
```

## ReliefModule

![ReliefModule](ReliefModule.png)

Lights a picture as a surface whose height is its brightness, with one lamp, cast shadows and gloss.

- effects; cost medium, 27.9 ms per frame
- Tags: lighting, material, depth, 3d
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| lamp | (-0.7, 0.5) | -3 to 3 | Where the lamp hangs, right and up from the middle, in frame heights. |
| lamp_height | 0.35 | 0.02 to 4 | Of the lamp over the surface. Low rakes, and draws out every ridge. |
| reach | 1.0 | 0.05 to 20 | How far its light carries before it is lost in the dark. |
| depth | 0.08 | 0 to 1 | Height of white above black, in frame heights. |
| round_px | 4.0 | 0 to 60 px | Rounds the edges, on a frame 900 high. Hard shapes need more. |
| gloss | 0.45 | 0 to 1 | From chalk to wet stone. |
| shadow | 0.8 | 0 to 1 | Depth of the shadows that the ridges throw. |
| ground | 1.0 | 0 to 1 | Light on what is black in the input. 0 keeps it black. |
| keep | 0.0 | 0 to 1 | How much of the picture's own light and colour stays. |
| intensity | 1.0 | 0 to 8 | Brightness of the lamp. |

```python
field.to(ReliefModule, lamp=(-0.8, 0.4), lamp_height=0.2, gloss=0.7).finish()
```

## ShadertoyModule

![ShadertoyModule](ShadertoyModule.png)

Runs your Shadertoy-style fragment shader file with iTime, iResolution and iChannel0..3.

- utility; cost low, 3.0 ms per frame
- Tags: custom-shader, evolving
- Inputs: iChannel0, iChannel1, iChannel2, iChannel3, audio_tex; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| frag_shader_path |  |  | Path to the Shadertoy-style fragment shader to run. |

```python
ShadertoyModule(ShadertoyParams(width=width, height=height, frag_shader_path="my.frag"))
```

## ShapesModule

![ShapesModule](ShapesModule.png)

Thin, precise rings, lines, grids, dot lattices and nested polygons on true black, in linear white light. Colour it with PaletteModule.

- generative; cost low, 6.6 ms per frame
- Tags: geometric, minimal, generator, clean
- Inputs: none; output linear
- Shown with: shape=polygon, count=12, spread=0.028, rotation=5.0, thickness_px=3.5

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| shape | ring | ring, line, grid, dot, polygon | ring: concentric circles. line: parallel lines. grid: square cells. dot: a count by count lattice. polygon: nested regular polygons. |
| count | 5 | 1 to 64 | Copies: rings, lines or polygons; grid cells or dots along each side. |
| radius | 0.4 | 0 to 2 | Radius of the outermost ring or polygon, or half the length of a line. Not used by grid and dot. |
| spread | 0.06 | 0 to 1 | Step between copies: inward for ring and polygon, else the spacing of lines, cells or dots. |
| thickness_px | 2.0 | 0 to 100 px | Stroke width on a frame 900 pixels high; it scales with the frame. A dot is four strokes wide. |
| rotation | 0.0 | -360 to 360 degrees | line, grid, dot: turns the whole figure. polygon: each one in turns this much further than the one outside it, a twist. ring: no effect. |
| glow | 0.3 | 0 to 1 | Reach of a tight halo, which ends in true black. |
| intensity | 1.0 | 0 to 8 | Brightness in linear light. Above 1 blooms. |
| sides | 6 | 3 to 16 | Sides of a polygon. |
| center | (0.0, 0.0) | -2 to 2 | Where the figure sits, right and up from the middle of the frame, in frame heights. |
| fill | 0.0 | 0 to 1 | ring and polygon: light inside the outline. At 1 it is a solid body, or a matte. |

```python
ShapesModule(ShapesParams(width=width, height=height, shape="polygon", count=12, spread=0.03, rotation=lambda: 4 * features.energy)).finish()
```

## SpectralVisualizerModule

![SpectralVisualizerModule](SpectralVisualizerModule.png)

Dot-matrix FFT spectrum, coloured from cyan through white to orange by height.

- audio_reactive; cost low, 9.5 ms per frame
- Tags: audio-reactive, frequency-split, colorful, rhythmic
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| num_bands | 512 | 1 to 512 | Number of FFT bins to visualize as vertical bars. |

```python
spectrum = SpectralVisualizerModule(
    SpectralVisualizerParams(width=width, height=height), FFTBands(audio, num_bands=512)
)
```

## StrokesModule

![StrokesModule](StrokesModule.png)

Lines, wireframes and soft bodies from a list, flat or in perspective, in one pass.

- generative; cost low, 2.4 ms per frame
- Tags: geometric, generator, clean, 3d
- Inputs: none; output linear
- Shown with: strokes=[(-1, -1, -1, -1, -1, 1, 5.0, 1.0), (-1, -1, -1, -1, 1, -1, 5.0, 1.0), (-1, -1, -1, 1, -1, -1, 5.0, 1.0), (-1, -1, 1, -1, 1, 1, 5.0, 1.0), (-1, -1, 1, 1, -1, 1, 5.0, 1.0), (-1, 1, -1, -1, 1, 1, 5.0, 1.0), (-1, 1, -1, 1, 1, -1, 5.0, 1.0), (-1, 1, 1, 1, 1, 1, 5.0, 1.0), (1, -1, -1, 1, -1, 1, 5.0, 1.0), (1, -1, -1, 1, 1, -1, 5.0, 1.0), (1, -1, 1, 1, 1, 1, 5.0, 1.0), (1, 1, -1, 1, 1, 1, 5.0, 1.0)], distance=4.5, orbit=28.0, tilt=22.0, haze=0.5

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| strokes |  |  | One row per stroke: x0, y0, x1, y1, width_px, light. In 3D: x0, y0, z0, x1, y1, z1, width_px, light, with y up and z towards the viewer. A stroke whose ends meet is a dot. A function is asked in every frame. |
| softness | 0.0 | 0 to 1 | How much of the width falls off softly: 0 is a clean line, 1 a glow. |
| add | False | 0 to 1 | Strokes that cross add up. Otherwise the brightest shows, so corners stay even. |
| intensity | 1.0 | 0 to 8 | Brightness of all strokes in linear light. |
| distance | 0.0 | 0 to 20 | From the camera to the middle of the figure. 0 is flat, without perspective. |
| orbit | 0.0 | -360 to 360 deg | Turn about the upright axis. |
| tilt | 0.0 | -90 to 90 deg | How far the camera looks from above. |
| lens | 1.2 | 0.2 to 6 | Focal length: low is wide and dramatic, high is flat. |
| haze | 0.0 | 0 to 4 | How fast light is lost with depth behind the nearest part. |
| center | (0.0, 0.0) | -2 to 2 | Where the middle of the figure sits in the frame, right and up. |

```python
# a square seen in perspective
corners = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]
StrokesModule(StrokesParams(width=width, height=height, distance=4.0, tilt=20.0,
    strokes=[(*corners[i - 1], *corners[i], 3.0, 1.0) for i in range(4)])).finish()
```

## SymmetryModule

![SymmetryModule](SymmetryModule.png)

Mirrors the input left to right, top to bottom, in quarters, or as a kaleidoscope.

- effects; cost low, 5.4 ms per frame
- Tags: transform, geometric, kaleidoscope, clean
- Inputs: input_texture; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| mode | kaleido | mirror_x, mirror_y, quad, kaleido | mirror_x: the left side mirrored onto the right. mirror_y: the top onto the bottom. quad: the top left quarter in all four. kaleido: mirrored wedges around the center. |
| segments | 6 | 1 to 32 | Kaleido only: how often the pattern repeats around. |
| rotation | 0.0 | -360 to 360 degrees | Turns the picture behind the mirrors, which stay where they are. |
| center | (0.5, 0.5) | 0 to 1 | Where the mirrors meet, as fractions of the frame from the bottom left. |

```python
source.to(SymmetryModule, mode="kaleido", segments=8, rotation=lambda: 10 * features.energy)
```

## TearModule

![TearModule](TearModule.png)

Slips slabs of the picture sideways, a new break for every hit, with clean edges and split colours.

- effects; cost low, 5.9 ms per frame
- Tags: fragmented, rhythmic, distortion
- Inputs: input_texture; output linear
- Shown with: amount=0.25, share=0.5, split=0.02

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| amount | 0.0 | 0 to 1 | Furthest slip, in frame heights. 0 is whole. |
| pattern | 0 | 0 to 100000 | Which break this is. Bind it to `kick_count`, so each hit breaks elsewhere. |
| bands | 14.0 | 1 to 200 | Slabs in the height of the frame, of uneven thickness. |
| share | 0.35 | 0 to 1 | How many of the slabs slip. |
| length | 1.0 | 0 to 1 | 1 slips whole slabs, less only a piece of each. |
| split | 0.0 | 0 to 0.2 | How far red and blue part where it is torn, in frame heights. |
| angle | 0.0 | -360 to 360 deg | Direction of the slip, anticlockwise. |

```python
source.to(TearModule, amount=lambda: 0.2 * features.kick, pattern=lambda: features.kick_count)
```

## TransformModule

![TransformModule](TransformModule.png)

Scales, rotates and moves where the input is sampled, so scale above 1 shows it smaller.

- utility; cost low, 4.5 ms per frame
- Tags: transform, clean, static
- Inputs: input_texture; output linear
- Shown with: angle=20.0, scale=(0.75, 0.75)

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| scale | (1.0, 1.0) | 0 to 8 | X/Y scale multipliers applied in the transform matrix. |
| angle | 0.0 | -360 to 360 | Rotation angle in degrees. |
| pivot | (0.5, 0.5) | 0 to 1 | Normalized pivot point used for scaling and rotation. |
| translate | (0.0, 0.0) | -1 to 1 | Normalized UV translation offset (x, y). |
| transform_order | SRT | SRT, STR, RST, RTS, TSR, TRS | Order of affine operations (permutation of S, R, T). |
| outside | black | black, mirror, smear | What shows beyond the edges of the input. smear draws its last pixels out. |

```python
source.to(TransformModule, angle=20.0, scale=(1.3, 1.3))
```

## UmbraModule

![UmbraModule](UmbraModule.png)

Luminous dye advected through a flow field, with three morphing emitter scenes.

- audio_reactive; cost medium, 11.9 ms per frame
- Tags: audio-reactive, feedback, fluid, evolving
- Inputs: audio; output linear
- Shown with: sim_height=270

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| scene | -1.0 | -1 to 2 | 0 corona, 1 strata, 2 lattice, fractions blend. Below 0 follows the music. |
| shot | -1.0 | -1 to 1 | 0 wide, 1 close (horizon, twin vortex). Below 0 alternates every 16 kicks. |
| intensity | 1.0 | 0 to 2 | How much dye the music emits. |
| flow | 1.0 | 0 to 3 | Speed of the flow field. |
| trail | 1.0 | 0.2 to 3 | How long dye hangs in the air. |
| palette | -1.0 | -1 to 2 | 0 ember, 1 ultraviolet, 2 bone, fractions blend. Below 0 each scene uses its own. |
| sim_height | 1080 | 90 to 4320 | Maximum height of the flow simulation in pixels. |

```python
umbra = UmbraModule(UmbraParams(width=width, height=height, audio=AudioFeatures(audio))).finish()
```

## VisualNoiseModule

![VisualNoiseModule](VisualNoiseModule.png)

Generates animated grayscale or RGBA procedural noise.

- core; cost low, 2.1 ms per frame
- Tags: noisy, evolving, monochrome, colorful
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| noise_size | medium | small, medium, large | Noise grain size preset. |
| color_mode | gray | gray, rgba | Output color mode for generated noise. |
| intensity | 1.0 | 0 to 1 | Overall output intensity multiplier. |
| speed | 1.0 | 0 to 4 | Animation speed multiplier for time-based noise updates. |

```python
VisualNoiseModule(VisualNoiseParams(width=width, height=height, noise_size="small", intensity=0.3))
```

## WaterModule

![WaterModule](WaterModule.png)

Puts black water under a picture: it mirrors it, breaks it up in waves, and rings spread from drops.

- effects; cost low, 7.1 ms per frame
- Tags: reflection, fluid, depth, rhythmic
- Inputs: input_texture; output linear
- Shown with: drops=[0.7], horizon=0.0

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| drops |  |  | Seconds since each drop fell, at most 8, such as `lambda: score.kicks`. |
| horizon | -0.15 | -0.5 to 0.5 | Where the water begins, up from the middle, in frame heights. |
| swell | 1.0 | 0 to 4 | Height of the waves. 0 is a mirror. |
| scale | 1.0 | 0.1 to 8 | How small and many the waves are. |
| speed | 1.0 | 0 to 4 | Speed of the waves. |
| mirror | 0.35 | 0 to 1 | How much is mirrored close to the viewer. Far away it is always most of it. |
| ripple | 1.0 | 0 to 4 | Height of the rings that the drops send out. |
| drop_at | (0.0, 5.0) | -40 to 40 | Where drops fall: right, and away from the viewer, in eye heights. |

```python
score = Score(features)
source.to(WaterModule, drops=lambda: score.kicks, horizon=-0.1).finish()
```

## WaveformModule

![WaveformModule](WaveformModule.png)

The newest samples of the sound, one to a column: left channel above, right below. The lower half of the wave is darker than black, for BitsModule(signed=True) to read.

- audio_reactive; cost low, 4.1 ms per frame
- Tags: audio-reactive, data, precise, monochrome
- Inputs: audio_input; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| gain | 1.0 | 0 to 16 | Level of the samples. |
| even | 0.85 | 0 to 1 | How far quiet sounds are raised to loud ones. 0 is the bare samples, and flashes. |
| hold | 0.6 | 0 to 4 s | How long the last sound stands in a gap. Black between hits is a flash. |

```python
WaveformModule(WaveformParams(width=width, height=height, audio_input=audio)).to(BitsModule, signed=True)
```
