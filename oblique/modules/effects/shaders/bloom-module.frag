#version 330 core
/*
bloom-module.frag
Adds the glow of the pyramid to the source. Linear in, linear out.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_source;
uniform sampler2D u_glow;
uniform float u_intensity;

#include "bloom-common.glsl"

void main() {
    vec4 source = texture(u_source, v_uv);
    fragColor = vec4(source.rgb + soft(u_glow, v_uv) * u_intensity, source.a);
}
