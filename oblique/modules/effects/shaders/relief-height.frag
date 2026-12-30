#version 330 core
// One axis of the blur that rounds the edges of the height. Red is the height.
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform vec2 u_axis;
uniform float u_first;  // 1 on the pass that reads the picture
uniform float u_round;  // in frame heights

#include "../../../shaders/colour.glsl"

float height(vec2 uv) {
    vec3 c = max(texture(u_input_texture, uv).rgb, 0.0);
    // As the eye sees it, and above white it rises ever slower
    if (u_first > 0.5) { float l = luma(c); return l <= 1.0 ? sqrt(l) : 1.0 + 0.5 * log(l); }
    return c.r;
}

void main() {
    float sum = 0.0, weight = 0.0;
    vec2 step_ = u_axis * vec2(u_resolution.y / u_resolution.x, 1.0) * u_round / 6.0;
    int n = u_round > 0.0 ? 12 : 0;
    for (int i = -n; i <= n; i++) {
        float w = exp(-float(i * i) / 72.0);
        sum += w * height(v_uv + step_ * float(i));
        weight += w;
    }
    fragColor = vec4(sum / weight, 0.0, 0.0, 1.0);
}
