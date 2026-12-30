#version 330
/*
composite.frag
Description: Blends two input textures using a selectable blend/composite operation.
Author: Oblique AI Agent
Inputs:
    uniform sampler2D u_top_tex; // Top input texture
    uniform sampler2D u_bottom_tex; // Bottom input texture
    uniform vec2 u_resolution; // Output resolution
    uniform int u_op; // Blend/composite operation selector
    uniform float u_mix; // Crossfade between bottom and blended result
*/

#ifdef GL_ES
precision mediump float;
#endif

// Lygia blend functions
#include "lygia/color/blend/average.glsl"
#include "lygia/color/blend/overlay.glsl"
#include "lygia/color/blend/hardLight.glsl"
#include "lygia/color/blend/colorBurn.glsl"
#include "lygia/color/blend/colorDodge.glsl"
#include "lygia/color/blend/hue.glsl"
#include "lygia/color/blend/color.glsl"
#include "lygia/color/blend/reflect.glsl"
#include "lygia/color/blend/glow.glsl"
#include "lygia/color/blend/pinLight.glsl"
#include "lygia/color/blend/negation.glsl"
#include "lygia/color/blend/linearLight.glsl"
#include "lygia/color/blend/vividLight.glsl"
#include "lygia/color/blend/hardMix.glsl"

uniform sampler2D u_top_tex;
uniform sampler2D u_bottom_tex;
uniform vec2 u_resolution;
uniform int u_op;
uniform float u_mix;

in vec2 v_uv;
out vec4 fragColor;

// lygia's blends are made for 0 to 1. Brighter pairs are scaled into that range and back,
// which changes nothing when neither is above 1.
#define SCALED(op) (op(top.rgb / peak, bottom.rgb / peak) * peak)

// Operation indices must match CompositeOp Enum order in Python
void main() {
    vec4 top = texture(u_top_tex, v_uv);
    vec4 bottom = texture(u_bottom_tex, v_uv);
    vec3 a = top.rgb;
    vec3 b = bottom.rgb;
    float peak = max(1.0, max(max(a.r, max(a.g, a.b)), max(b.r, max(b.g, b.b))));

    if (u_op == 24 || u_op == 25) { // PASSTHROUGH: one input, alpha and all
        fragColor = mix(bottom, u_op == 24 ? top : bottom, u_mix);
        return;
    }
    if (u_op == 26) { // ATOP: alpha-over composite, u_mix scales overlay visibility
        float cover = clamp(top.a * u_mix, 0.0, 1.0);
        fragColor = vec4(max(mix(b, a, cover), 0.0), max(bottom.a, cover));
        return;
    }

    if (u_op == 27) { // LIGHT: the sum of both, whatever their alpha
        fragColor = vec4(max(b + a * u_mix, 0.0), clamp(max(bottom.a, top.a * u_mix), 0.0, 1.0));
        return;
    }

    vec3 colour = a;
    if (u_op == 0) colour = a + b;  // ADD: sum
    else if (u_op == 1) colour = blendAverage(a, b);  // AVERAGE
    else if (u_op == 2) colour = a * b;  // MULTIPLY
    else if (u_op == 3) colour = a + b - min(a, 1.0) * min(b, 1.0);  // SCREEN: 1 - (1-a)(1-b) up to 1, and no less than either input above it
    else if (u_op == 4) colour = SCALED(blendOverlay);  // OVERLAY
    else if (u_op == 5) colour = abs(a - b);  // DIFFERENCE
    else if (u_op == 6) colour = max(a + b - 1.0, 0.0);  // SUBTRACT
    else if (u_op == 7) colour = SCALED(blendHardLight);  // HARDLIGHT
    else if (u_op == 8) colour = SCALED(blendColorBurn);  // COLORBURN
    else if (u_op == 9) colour = SCALED(blendColorDodge);  // COLORDODGE
    else if (u_op == 10) colour = SCALED(blendHue);  // HUE
    else if (u_op == 11) colour = SCALED(blendColor);  // COLOR
    else if (u_op == 12) colour = SCALED(blendReflect);  // REFLECT
    else if (u_op == 13) colour = SCALED(blendGlow);  // GLOW
    else if (u_op == 14) colour = SCALED(blendPinLight);  // PINLIGHT
    else if (u_op == 15) colour = a + b - 2.0 * min(a, 1.0) * min(b, 1.0);  // EXCLUSION
    else if (u_op == 16) colour = SCALED(blendNegation);  // NEGATION
    else if (u_op == 17) colour = max(a + b - 1.0, 0.0);  // LINEARBURN
    else if (u_op == 18) colour = a + b;  // LINEARDODGE: sum
    else if (u_op == 19) colour = SCALED(blendLinearLight);  // LINEARLIGHT
    else if (u_op == 20) colour = SCALED(blendVividLight);  // VIVIDLIGHT
    else if (u_op == 21) colour = SCALED(blendHardMix);  // HARDMIX
    else if (u_op == 22) colour = min(a, b);  // DARKEN
    else if (u_op == 23) colour = max(a, b);  // LIGHTEN

    // Alpha-aware compositing: where top is transparent, show bottom through.
    vec4 result = vec4(mix(b, colour, top.a), mix(bottom.a, 1.0, top.a));
    result = mix(bottom, result, u_mix);
    // No light is negative. Light above 1 stays for the finishing step.
    fragColor = vec4(max(result.rgb, 0.0), clamp(result.a, 0.0, 1.0));
}
