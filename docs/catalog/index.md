# Module catalogue

Written by `oblique catalog`; do not edit. Modules with a texture input are shown before and after on a test card, the others at 1, 3 and 5 seconds of `test:groove`. Times are per frame at 480x270 on the machine that built this, so compare them with each other only.

## BarrelDistortionModule

![BarrelDistortionModule](BarrelDistortionModule.png)

Applies barrel or pincushion distortion to texture UV coordinates.

- effects; cost low, 4.0 ms per frame
- Tags: distortion, transform, geometric
- Inputs: input_texture; output display
- Shown with: strength=0.5

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| strength | 0.1 | -1 to 1 | Distortion strength (positive=barrel, negative=pincushion). |
| center | [0.5, 0.5] | 0 to 1 | Normalized UV center point of distortion. |

## BloomGradeModule

![BloomGradeModule](BloomGradeModule.png)

Finishing pass with wide bloom, lens fringing, filmic tone map, vignette and grain.

- effects; cost low, 20.3 ms per frame
- Tags: bloom, color-grade, clean
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| exposure | 1.0 | 0 to 4 | Gain before tone mapping. 0 is blackout. |
| bloom | 0.6 | 0 to 2 | Strength of the glow. |
| fringe | 0.35 | 0 to 2 | Colour fringing towards the edges. |
| grain | 0.5 | 0 to 2 | Film grain. Also hides banding on projectors. |

## BloomModule

![BloomModule](BloomModule.png)

Soft glow around bright parts, in linear light. Follow it with GradeModule, or use finish().

- effects; cost high, 33.0 ms per frame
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

- audio_reactive; cost low, 12.2 ms per frame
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

Applies Gaussian blur to upstream textures with configurable kernel size.

- effects; cost medium, 9.0 ms per frame
- Tags: blur, muted, organic
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| blur_amount | 10.0 | 0 to 128 | Blur radius in pixels (module-level control). |
| kernel_size | 5 | 1 to 64 | Gaussian kernel radius/size used by the blur shader. |

## BrokenCirclesModule

![BrokenCirclesModule](BrokenCirclesModule.png)

Five thick noise-shaded rings, each lit and sized by its own modulation operator.

- audio_reactive; cost low, 9.9 ms per frame
- Tags: geometric, audio-reactive, pulsing, minimal
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| modulators |  |  | List of five modulation operators, one per circle ring. |

```python
rings = BrokenCirclesModule(
    BrokenCirclesParams(width=width, height=height, modulators=[kick, bass, mid, hat, energy])
)
```

## CalabiYau

![CalabiYau](CalabiYau.png)

Raymarched Calabi-Yau manifold cross-section with audio-reactive folds.

- generative; cost medium, 18.1 ms per frame
- Tags: geometric, 3d, raymarching, audio-reactive, organic
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| speed | 0.6 | 0 to 3 | Rotation speed. |
| n_folds | 5.0 | 3 to 8 | Number of CY lobes. |
| scale | 0.4 | 0.1 to 1 | Surface radius. |
| fold_depth | 0.22 | 0 to 0.4 | Depth of surface folds. |
| amplitude | 0.0 | 0 to 1 | Audio amplitude. |
| bass | 0.0 | 0 to 1 | Low-frequency energy. |
| centroid | 0.0 | 0 to 1 | Spectral centroid. |

## CircleEcho

![CircleEcho](CircleEcho.png)

Thin concentric rings with echoes, deformed by FFT bands.

- audio_reactive; cost low, 38.8 ms per frame
- Tags: geometric, audio-reactive, pulsing, rhythmic
- Inputs: audio_level; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| n_circles | 8 | 1 to 16 | Number of concentric circles to render. |
| mod_depth | 0.8 | 0 to 1 | Depth of radial modulation applied to each circle. |

```python
rings = CircleEcho(CircleEchoParams(width=width, height=height, n_circles=12), FFTBands(audio, num_bands=16))
```

## CompositeModule

![CompositeModule](CompositeModule.png)

Composites two texture sources using blend and passthrough operations.

- composition; cost medium, 4.9 ms per frame
- Tags: composite, clean, transform
- Inputs: top_texture, bottom_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| operation | ADD | add, average, multiply, screen, overlay, difference, subtract, hardlight, colorburn, colordodge, hue, color, reflect, glow, pinlight, exclusion, negation, linearburn, lineardodge, linearlight, vividlight, hardmix, darken, lighten, passthrough_top, passthrough_bottom, atop | Blend/composite operation used to combine top and bottom textures. |
| mix | 1.0 | 0 to 1 | Blend amount. 0.0=bottom only, 1.0=full blend |

## DebugModule

![DebugModule](DebugModule.png)

Displays numeric debug values with minimal shader output.

- utility; cost low, 2.5 ms per frame
- Tags: minimal, clean, static
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| number | 0.0 | -1e+06 to 1e+06 | Numeric value exposed to the debug shader for inspection. |

## FeedbackModule

![FeedbackModule](FeedbackModule.png)

Blends current and previous frames to create feedback trails.

- effects; cost low, 4.0 ms per frame
- Tags: feedback, distortion, evolving
- Inputs: input_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| feedback_strength | 0.97 | 0 to 1 | Per-frame blend amount from the previous frame. |
| direction | [0.0, 0.0] | -1 to 1 | UV offset applied when sampling the previous feedback frame. |

## GradeModule

![GradeModule](GradeModule.png)

Finishing step: exposure, contrast, tone map, lens effects and dither, from linear light to sRGB.

- effects; cost low, 7.3 ms per frame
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

- audio_reactive; cost low, 19.1 ms per frame
- Tags: geometric, glitch, rhythmic
- Inputs: swapped_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| grid_size | 8 | 0 to 64 | Number of cells per axis in the swap grid. 0 passes the input through. |
| swap_frequency | 1.0 | 0 to 20 | Swap cadence in Hz. |
| swap_phase | 0.0 | 0 to 6.2832 | Phase offset applied to swap timing. |
| num_swaps | 8 | 1 to 64 | Number of swap pairs applied each frame. |

```python
swapped = source.to(GridSwapModule, grid_size=8, swap_frequency=2.0)
```

## IkedaTestPatternModule

![IkedaTestPatternModule](IkedaTestPatternModule.png)

Flickering rows of black and white bars, in the manner of a data test pattern.

- audio_reactive; cost low, 46.2 ms per frame
- Tags: geometric, minimal, glitch, monochrome
- Inputs: none; output linear

```python
pattern = IkedaTestPatternModule(IkedaTestPatternParams(width=width, height=height))
```

## IkedaTinyBarcodeModule

![IkedaTinyBarcodeModule](IkedaTinyBarcodeModule.png)

Fine-grained flickering barcode whose density follows 512 FFT bands.

- audio_reactive; cost low, 32.8 ms per frame
- Tags: glitch, geometric, audio-reactive, rhythmic, monochrome, dense
- Inputs: fft_bands; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| speed_scale | 1.0 | 0 to 4 | Time multiplier controlling pattern animation speed. |
| pattern_intensity | 1.0 | 0 to 4 | Brightness multiplier applied to the final binary pattern. |
| barcode_width | 32.0 | 1 to 512 | Horizontal scaling factor for barcode element width. |
| noise_scale | 512.0 | 8 to 2048 | Vertical quantization scale used by the hash noise function. |
| threshold | 0.1 | 0 to 1 | Threshold subtracted from FFT values before pattern gating. |

```python
barcode = IkedaTinyBarcodeModule(
    IkedaTinyBarcodeParams(width=width, height=height, fft_bands=FFTBands(audio, num_bands=512))
)
```

## LevelModule

![LevelModule](LevelModule.png)

Applies level controls such as brightness, contrast, and gamma.

- effects; cost low, 3.8 ms per frame
- Tags: clean, composite, transform, muted
- Inputs: parent_module; output display
- Shown with: contrast=1.8, gamma=0.6

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| invert | False |  | Invert output colors after other level operations. |
| black_level | 0.0 | 0 to 1 | Luminance threshold below which pixels are clamped to black. |
| brightness | 0.0 | -1 to 1 | Linear RGB offset added after contrast. |
| gamma | 1.0 | 0.1 to 4 | Gamma correction factor (1.0 leaves gamma unchanged). |
| contrast | 1.0 | 0 to 4 | Contrast multiplier around mid-gray. |
| opacity | 1.0 | 0 to 1 | Final alpha multiplier. |

## MITParticlesModule

![MITParticlesModule](MITParticlesModule.png)

A ring of orbiting white particles, simulated on the GPU. Drive its values from audio.

- audio_reactive; cost high, 123.0 ms per frame
- Tags: particle, geometric, minimal, flowing, monochrome
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| num_particles | 200 | 1 to 2000 | Number of simulated particles (higher values increase GPU cost). |
| circle_radius | 200.0 | 1 to 4000 | Radius of the orbit, in pixels of a frame 900 high. |
| gravity_strength | 6.0 | 0 to 50 | Radial spring force pulling particles toward the orbit. |
| swirl_strength | 140.0 | 0 to 800 | Tangential swirl acceleration applied to particles. |
| noise_strength | 20.0 | 0 to 400 | Random acceleration noise injected into particle motion. |
| particle_size | 3.0 | 0.1 to 24 | Size of a particle, in pixels of a frame 900 high. |

```python
ring = MITParticlesModule(MITParticlesParams(width=width, height=height, circle_radius=250.0))
```

## MediaModule

![MediaModule](MediaModule.png)

Loads image files into textures with configurable aspect handling.

- core; cost low, 2.5 ms per frame
- Tags: static, clean, muted, composite
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| file_path |  |  | Path to the image file to load as a texture. |
| aspect_mode | PRESERVE | stretch, preserve, cover, fill | How the source image is fit into the output frame. |

## MeshShroudModule

![MeshShroudModule](MeshShroudModule.png)

Sixty-four fine white lines stacked into a rippling ribbon that follows FFT bands.

- audio_reactive; cost low, 45.0 ms per frame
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

## PauricSquaresModule

![PauricSquaresModule](PauricSquaresModule.png)

Repeats its input in a grid of small squares.

- audio_reactive; cost low, 25.2 ms per frame
- Tags: geometric, minimal, dense
- Inputs: motif_texture; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| tile_size | 8 | 1 to 128 | Copies of the input per axis. |

```python
tiled = source.to(PauricSquaresModule, tile_size=8)
```

## PolkaDotsModule

![PolkaDotsModule](PolkaDotsModule.png)

Colorful polka dots on transparent background with controllable grid and palette.

- effects; cost low, 2.1 ms per frame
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

## ProtoplasmModule

![ProtoplasmModule](ProtoplasmModule.png)

Generates organic ray-marched forms modulated by procedural noise.

- audio_reactive; cost high, 39.4 ms per frame
- Tags: organic, audio-reactive, flowing, chaotic, evolving
- Inputs: none; output display

## RotatingCube

![RotatingCube](RotatingCube.png)

Wireframe rotating cube with audio-reactive size, glow, and color.

- generative; cost low, 7.3 ms per frame
- Tags: geometric, wireframe, 3d, audio-reactive, minimal
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| speed | 1.0 | 0 to 5 | Rotation speed multiplier. |
| edge_width | 2.0 | 0.5 to 8 | Width of cube edges in pixels. |
| cube_size | 0.2 | 0.1 to 0.8 | Size of the cube relative to the viewport. |
| amplitude | 0.0 | 0 to 1 | Overall audio amplitude (RMS). |
| bass | 0.0 | 0 to 1 | Low-frequency energy for bass-driven effects. |
| centroid | 0.0 | 0 to 1 | Spectral centroid for color temperature. |
| explode | 0.0 | 0 to 1 | Vertex displacement strength on transients. |

## RyojiLines

![RyojiLines](RyojiLines.png)

Soft vertical columns of light, one per FFT band, with waves running down them.

- audio_reactive; cost low, 238.1 ms per frame
- Tags: minimal, audio-reactive, frequency-split, rhythmic, monochrome
- Inputs: none; output linear

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| num_bands | 512 | 1 to 512 | Number of FFT bands drawn. |
| fade_rate | 0.3 | 0 to 0.99 | Height, from the bottom of its cycle, at which a line starts to fade. |
| band_levels_processor |  |  | FFT processor supplying band amplitudes, if not given to the module. |
| spectral_centroid_processor |  |  | Spectral centroid that sets the speed, if not given to the module. |

```python
lines = RyojiLines(
    RyojiLinesParams(width=width, height=height, num_bands=128),
    FFTBands(audio, num_bands=512),
    SpectralCentroid(audio),
)
```

## ShadertoyModule

![ShadertoyModule](ShadertoyModule.png)

Runs Shadertoy-style fragment shaders with mapped compatibility uniforms.

- utility; cost medium, 3.2 ms per frame
- Tags: evolving, colorful, frequency-split, audio-reactive
- Inputs: iChannel0, iChannel1, iChannel2, iChannel3, audio_tex; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| frag_shader_path |  |  | Path to the Shadertoy-style fragment shader to run. |

## SpectralVisualizerModule

![SpectralVisualizerModule](SpectralVisualizerModule.png)

Dot-matrix FFT spectrum, coloured from cyan through white to orange by height.

- audio_reactive; cost low, 30.5 ms per frame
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

## TransformModule

![TransformModule](TransformModule.png)

Applies affine UV transformations using a configurable mat3 pipeline.

- utility; cost low, 3.6 ms per frame
- Tags: transform, clean, static
- Inputs: input_texture; output display
- Shown with: angle=20.0, scale=[0.75, 0.75]

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| scale | [1.0, 1.0] | 0 to 8 | X/Y scale multipliers applied in the transform matrix. |
| angle | 0.0 | -360 to 360 | Rotation angle in degrees. |
| pivot | [0.5, 0.5] | 0 to 1 | Normalized pivot point used for scaling and rotation. |
| translate | [0.0, 0.0] | -1 to 1 | Normalized UV translation offset (x, y). |
| transform_order | SRT | SRT, STR, RST, RTS, TSR, TRS | Order of affine operations (permutation of S, R, T). |

## UmbraModule

![UmbraModule](UmbraModule.png)

Luminous dye advected through a flow field, with three morphing emitter scenes.

- audio_reactive; cost medium, 27.7 ms per frame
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

- core; cost low, 2.0 ms per frame
- Tags: noisy, evolving, monochrome, colorful
- Inputs: none; output display

| Value | Default | Range | Meaning |
| --- | --- | --- | --- |
| noise_size | medium | small, medium, large | Noise grain size preset. |
| color_mode | gray | gray, rgba | Output color mode for generated noise. |
| intensity | 1.0 | 0 to 1 | Overall output intensity multiplier. |
| speed | 1.0 | 0 to 4 | Animation speed multiplier for time-based noise updates. |
