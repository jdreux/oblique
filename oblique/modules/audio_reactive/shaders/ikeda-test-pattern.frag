#version 330
/*
Ikeda test pattern (adapted from a ShaderToy snippet): 32 rows of black and white bars, cut by
slowly moving noise, each row underlined by a white divider.
*/
uniform vec2 u_resolution;
uniform float u_time;

out vec4 fragColor;

#include "lygia/generative/snoise.glsl"

const float ROWS = 32.0;

vec4 reference_colour(vec2 uv) {
    float row = floor(uv.y * ROWS);
    float noise = snoise(vec3(vec2(uv.x, row / ROWS) * 64.0, u_time * 0.5));
    bool divider = fract(uv.y * ROWS) < 0.15;
    return vec4(vec3(fract(0.5 + 0.5 * noise) < 0.5 || divider ? 1.0 : 0.0), 1.0);
}

#include "../../../shaders/reference.glsl"

void main() {
    fragColor = reference_average(gl_FragCoord.xy, u_resolution);
}
