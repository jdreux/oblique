#version 330 core
#include "polka-dots-common.glsl"

void main() {
    vec4 dot_ = dots(v_uv);
    fragColor = vec4(dot_.rgb * dot_.a, dot_.a);  // on black, the edge is as soft as the alpha
}
