#version 330 core
/*
symmetry.frag
Folds the picture over mirrors that meet at the center. Works in pixels, so angles and circles stay true.
*/
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform int u_mode;         // 0 mirror_x, 1 mirror_y, 2 quad, 3 kaleido
uniform int u_segments;
uniform float u_rotation;   // degrees
uniform vec2 u_center;

const float PI = 3.14159265;

void main() {
    vec2 center = u_center * u_resolution;
    vec2 p = gl_FragCoord.xy - center;

    if (u_mode == 0) {
        p.x = -abs(p.x);
    } else if (u_mode == 1) {
        p.y = abs(p.y);
    } else if (u_mode == 2) {
        p = vec2(-abs(p.x), abs(p.y));
    } else {
        float wedge = 2.0 * PI / float(u_segments);
        float r = length(p);
        float a = r > 0.0 ? mod(atan(p.x, p.y), wedge) : 0.0;  // from straight up
        a = min(a, wedge - a);
        p = r * vec2(sin(a), cos(a));
    }

    float turn = radians(u_rotation);
    p = mat2(cos(turn), sin(turn), -sin(turn), cos(turn)) * p;

    // Past the frame the picture repeats mirrored, so there is no edge to see
    vec2 uv = 1.0 - abs(mod((p + center) / u_resolution, 2.0) - 1.0);
    vec2 half_texel = 0.5 / vec2(textureSize(u_input_texture, 0));
    fragColor = texture(u_input_texture, clamp(uv, half_texel, 1.0 - half_texel));
}
