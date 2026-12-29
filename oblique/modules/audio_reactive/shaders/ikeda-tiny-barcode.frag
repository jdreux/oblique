#version 330
/*
Ikeda Tiny Barcode Pattern Shader for Oblique
Author: AI/Oblique (adapted from ShaderToy https://www.shadertoy.com/view/XtdcWS)
Description: Generates a glitchy barcode pattern inspired by Ikeda's work
Inputs:
  uniform vec2 u_resolution; // Viewport resolution
  uniform float u_time; // Current time for animation
  uniform float u_pattern_intensity; // Pattern intensity multiplier
  uniform float u_barcode_width; // Width of barcode elements
  uniform float u_noise_scale; // Scale of noise pattern
  uniform float u_threshold; // Threshold for pattern generation
*/

uniform vec2 u_resolution;
uniform float u_time;
uniform float u_pattern_intensity;
uniform float u_barcode_width;
uniform float u_noise_scale;
uniform float u_threshold;
uniform float u_fft_bands[512];

out vec4 fragColor;

// Noise function adapted from Shadertoy implementation
float N(vec2 u) {
    return fract(sin(dot(floor(u * u_noise_scale), vec2(12.13, 4.47))) * 13.5 + u_time);
}

vec4 reference_colour(vec2 u) {
    // Apply barcode pattern transformation
    u.y -= mod(u.y, 1.0 / u_noise_scale);
    u *= vec2(exp2(floor(u.y * 5.0)), u.y);

    // Sample input fft for modulation
    float t = u_fft_bands[min(int(u.y * 512.0), 511)] - u_threshold;
    float n = N(u) - t;

    // Apply barcode width scaling
    u.x /= u_barcode_width;

    float pattern = step(0.0, n * (t - N(u)));
    return vec4(vec3(pattern * u_pattern_intensity), 1.0);
}

#include "../../../shaders/reference.glsl"

void main() {
    fragColor = reference_average(gl_FragCoord.xy, u_resolution);
}
