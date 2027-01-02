#version 330 core
/*
bloom-grade.frag
BloomModule and GradeModule in one pass, with the values this module has always had: the glow
is added after fringing, exposure is a linear gain and the output uses a 2.2 gamma.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_source;
uniform sampler2D u_bloom0;
uniform sampler2D u_bloom1;
uniform sampler2D u_bloom2;
uniform sampler2D u_bloom3;
uniform sampler2D u_bloom4;
uniform vec2 u_resolution;
uniform float u_grain_frame;
uniform float u_exposure;
uniform float u_bloom;
uniform float u_fringe;
uniform float u_grain;

#include "../../../shaders/colour.glsl"
#include "bloom-common.glsl"
#include "grade-common.glsl"

void main() {
    vec3 col = fringe_fetch(u_source, v_uv, u_fringe);
    vec3 glow = soft(u_bloom0, v_uv) * 0.10 + soft(u_bloom1, v_uv) * 0.16
              + soft(u_bloom2, v_uv) * 0.22 + soft(u_bloom3, v_uv) * 0.26 + soft(u_bloom4, v_uv) * 0.26;
    col += glow * u_bloom;

    col = tonemap_aces(col * u_exposure * vignette_gain(v_uv, u_resolution.x / u_resolution.y, 0.55));
    col = pow(col, vec3(1.0 / 2.2));

    float g = film_grain(gl_FragCoord.xy, u_grain_frame);
    col += g * u_grain * 0.055 * (1.0 - 0.7 * luma(col)) * step(0.0001, u_exposure);
    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
