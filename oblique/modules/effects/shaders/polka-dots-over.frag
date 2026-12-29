#version 330 core
#include "polka-dots-common.glsl"

uniform sampler2D u_input_texture;

void main() {
    vec4 below = texture(u_input_texture, v_uv);
    vec4 dot_ = dots(v_uv);
    fragColor = vec4(mix(below.rgb, dot_.rgb, dot_.a), mix(below.a, 1.0, dot_.a));
}
