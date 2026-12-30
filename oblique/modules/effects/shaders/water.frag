#version 330 core
/*
water.frag
A pixel below the horizon meets a plane of water one unit under the eye. The slope of the waves there
bends its way back up to the picture. After projects/triptych/halo/halo.frag.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform float u_ages[8];   // seconds since each drop fell
uniform float u_horizon;
uniform float u_swell;
uniform float u_scale;
uniform float u_phase;
uniform float u_mirror;
uniform float u_ripple;
uniform vec2 u_drop_at;

#include "noise.glsl"

// Slope of the water at p. What is finer than span, the size of the pixel there, goes into rough instead
vec2 slope(vec2 p, vec2 span, out float rough) {
    vec2 s = vec2(0.0);
    rough = 0.0;
    float f = 0.5 * u_scale, a = 0.085 * u_swell;
    mat2 turn = mat2(0.80, 0.60, -0.60, 0.80), back = mat2(1.0);
    vec2 q = p;
    for (int i = 0; i < 6; i++) {
        vec3 n = noise_grad(q * f + vec2(0.24, 0.52) * u_phase * (1.0 + 0.35 * float(i)) + float(i) * 13.7);
        float keep = 1.0 - smoothstep(0.25, 1.1, max(span.x, span.y * 0.35) * f);
        s += back * n.yz * a * keep;
        rough += a * a * (1.0 - keep);
        q = turn * q;
        back = back * transpose(turn);
        f *= 1.93;
        a *= 0.60;
    }
    vec2 from = p - u_drop_at;
    float r = length(from);
    for (int i = 0; i < 8; i++) {
        float age = u_ages[i];
        if (age < 0.0 || age > 6.0) continue;
        float x = r - age * 2.6, w = 0.22 + 0.10 * age;
        float packet = exp(-x * x / (w * w)) * exp(-age * 0.6) * (1.0 - exp(-age * 9.0));
        s += from / max(r, 0.05) * sin(x * 9.0) * packet * 0.24 * u_ripple * (1.0 - smoothstep(0.15, 0.6, span.y * 0.35));
    }
    return s;
}

// The picture at p, in frame heights from the middle. It fades to black outside the frame
vec3 above(vec2 p, vec2 wide) {
    vec2 uv = p / wide + 0.5;
    vec2 in_ = smoothstep(vec2(-0.02), vec2(0.02), 0.52 - abs(uv - 0.5));
    return max(texture(u_input_texture, clamp(uv, 0.0, 1.0)).rgb, 0.0) * in_.x * in_.y;
}

void main() {
    vec2 wide = vec2(u_resolution.x / u_resolution.y, 1.0);
    vec2 p = (v_uv - 0.5) * wide;
    float px = 1.0 / u_resolution.y;
    float down = u_horizon - p.y;
    vec3 col = above(p, wide);
    if (down > -px) {
        const float LENS = 1.1;
        float dip = max(down, 0.4 * px) / LENS;    // tangent of the angle below the horizon
        float t = 1.0 / dip;                        // how far away the water is
        vec2 at = vec2(p.x / LENS * t, t);
        vec2 span = vec2(px / LENS * t, px / LENS * t * t);
        float rough;
        vec2 g = slope(at, span, rough) / (1.0 + 0.012 * t);
        // Seen this flat, a slope away from us moves the picture up twice as far, sideways only by its tilt
        vec2 look = vec2(p.x - 2.0 * g.x * dip * LENS * 1.4, u_horizon + max(down - 2.0 * g.y * LENS * 0.55, 0.0));
        float blur = (sqrt(rough) * 0.8 + 0.030 * u_swell) * LENS * 0.6;
        vec3 sum = vec3(0.0);
        float weight = 0.0;
        for (int i = -5; i <= 5; i++) {
            float o = float(i) / 5.0, w = exp(-2.5 * o * o);
            vec2 q = look + vec2(0.12 * o * blur * sin(float(i) * 2.4), o * blur);
            q.y = u_horizon + abs(q.y - u_horizon);
            sum += w * above(q, wide);
            weight += w;
        }
        float facing = dip / sqrt(1.0 + dip * dip);
        float share = u_mirror + (1.0 - u_mirror) * pow(1.0 - facing, 4.0);
        col = mix(col, sum / weight * share, clamp(down / px + 0.5, 0.0, 1.0));
    }
    fragColor = vec4(col, 1.0);
}
