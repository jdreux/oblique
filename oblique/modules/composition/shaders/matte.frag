#version 330 core
/*
matte.frag
The input where the matte is bright, the other picture where it is dark. Linear in and out.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_matte_texture;
uniform sampler2D u_under_texture;
uniform vec2 u_resolution;
uniform float u_level;
uniform float u_feather;
uniform float u_invert;
uniform float u_amount;
uniform float u_edge;
uniform float u_edge_width;  // in frame heights

#include "../../../shaders/colour.glsl"

float seen(vec2 uv) { return linear_to_srgb(vec3(min(luma(max(texture(u_matte_texture, uv).rgb, 0.0)), 1.0))).r; }

void main() {
    vec2 step_ = 1.0 / u_resolution;
    float m = seen(v_uv);
    vec2 slope = 0.5 * vec2(seen(v_uv + vec2(step_.x, 0.0)) - seen(v_uv - vec2(step_.x, 0.0)),
                            seen(v_uv + vec2(0.0, step_.y)) - seen(v_uv - vec2(0.0, step_.y)));
    float per_pixel = max(length(slope), 1e-5);
    float past = m - u_level;
    float half_ = max(0.5 * u_feather, 0.75 * per_pixel);  // never sharper than the pixels can show
    float open = smoothstep(-half_, half_, past);
    if (u_level <= 0.0) open = 1.0;                         // all the way open, and all the way shut
    if (u_level >= 1.0) open = 0.0;
    open = mix(open, 1.0 - open, u_invert) * u_amount;

    vec4 top = texture(u_input_texture, v_uv), under = texture(u_under_texture, v_uv);
    vec4 col = mix(under, top, open);
    if (u_edge > 0.0) {
        // From the cut to here, in frame heights, by how steep the matte is
        float away = abs(past) / per_pixel / u_resolution.y;
        float line = exp(-pow(away / (0.5 * u_edge_width), 2.0)) * smoothstep(0.0003, 0.002, per_pixel * u_resolution.y / 900.0);
        col.rgb += u_edge * u_amount * line;
        col.a = max(col.a, min(line, 1.0));
    }
    fragColor = vec4(max(col.rgb, 0.0), clamp(col.a, 0.0, 1.0));
}
