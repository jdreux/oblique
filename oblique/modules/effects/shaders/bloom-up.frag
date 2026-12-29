#version 330 core
/*
bloom-up.frag
Adds the levels below, spread by a tent filter, to this level. Adding the pyramid
up one level at a time gives a round, smooth glow.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_level_tex;  // this level
uniform sampler2D u_below;      // the sum of the smaller ones
uniform float u_level_weight;
uniform float u_below_weight;

#include "bloom-common.glsl"

void main() {
    fragColor = vec4(texture(u_level_tex, v_uv).rgb * u_level_weight + soft(u_below, v_uv) * u_below_weight, 1.0);
}
