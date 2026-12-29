#version 330 core
/*
grade-module.frag
Turns linear light into a display-ready sRGB picture: fringe, exposure and vignette,
saturation, contrast, tone map, sRGB, grain and dither.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform float u_exposure;  // stops
uniform float u_contrast;
uniform float u_saturation;
uniform int u_tonemap;     // 0 none, 1 aces, 2 reinhard
uniform float u_fringe;
uniform float u_vignette;
uniform float u_grain;
uniform float u_dither;
uniform float u_grain_frame;
uniform float u_dither_frame;

#include "../../../shaders/colour.glsl"
#include "grade-common.glsl"

const float MID_GREY = 0.18;

void main() {
    vec3 col = max(fringe_fetch(u_input_texture, v_uv, u_fringe), 0.0);
    col *= exp2(u_exposure) * vignette_gain(v_uv, u_resolution.x / u_resolution.y, u_vignette);
    col = max(mix(vec3(luma(col)), col, u_saturation), 0.0);
    // A power curve around mid grey: black stays black
    col = MID_GREY * pow(col / MID_GREY, vec3(u_contrast));

    if (u_tonemap == 1) col = tonemap_aces(col);
    else if (u_tonemap == 2) col /= 1.0 + luma(col);
    col = linear_to_srgb(clamp(col, 0.0, 1.0));

    // Grain lives in the lit parts only, so black stays black
    float light = luma(col);
    col += film_grain(gl_FragCoord.xy, u_grain_frame) * u_grain * 0.055
         * (1.0 - 0.7 * light) * smoothstep(0.0, 0.08, light);

    // Interleaved gradient noise: neighbours differ, so steps of the 8-bit output break up.
    // Its size never exceeds the value itself, so exact black is untouched.
    vec2 p = gl_FragCoord.xy + 5.588238 * u_dither_frame;
    float noise = 2.0 * fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))) - 1.0;
    col += u_dither * noise * min(col, 1.0 / 255.0);
    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
