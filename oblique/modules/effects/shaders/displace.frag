#version 330 core
/*
displace.frag
Reads the input at a shifted place. Outside the frame the input is mirrored, so edges never smear.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_map_texture;
uniform vec2 u_resolution;
uniform float u_phase;  // time times speed, without a jump when the speed changes
uniform int u_mode;  // 0 noise, 1 map, 2 radial
uniform float u_amount;
uniform float u_scale;

#include "noise.glsl"

const float TAU = 6.2831853;

// The shift at uv, in frame heights
vec2 shift(vec2 uv) {
    if (u_mode == 1) return clamp(texture(u_map_texture, uv).rg, -1.0, 1.0);
    vec2 p = (uv - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0);
    float c = u_phase;
    if (u_mode == 2) {
        float r = length(p);
        // no direction at the centre, so the ripple starts from nothing there
        return p / max(r, 1e-5) * sin(TAU * (r * u_scale - c)) * smoothstep(0.0, 0.25 / u_scale, r);
    }
    vec2 q = p * u_scale;
    vec2 n = vec2(noise(q + vec2(c, 0.6 * c)), noise(q + 31.7 + vec2(-0.7 * c, c)))
           + 0.4 * vec2(noise(q * 2.3 + 11.3 - vec2(c, c)), noise(q * 2.3 + 57.1 + vec2(c, -c)));
    return (n - 0.7) * 2.0 / 1.4;
}

vec4 mirrored(vec2 uv) {
    return texture(u_input_texture, 1.0 - abs(1.0 - mod(uv, 2.0)));  // mirrored repeat
}

// Catmull-Rom in five bilinear reads: a shifted thin line stays as sharp as it was
vec4 fetch(vec2 uv) {
    vec2 size = vec2(textureSize(u_input_texture, 0));
    vec2 pos = uv * size, c = floor(pos - 0.5) + 0.5, f = pos - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 p0 = (c - 1.0) / size, p3 = (c + 2.0) / size, p12 = (c + w2 / w12) / size;
    vec4 s = mirrored(vec2(p12.x, p0.y)) * w12.x * w0.y + mirrored(vec2(p0.x, p12.y)) * w0.x * w12.y
           + mirrored(p12) * w12.x * w12.y + mirrored(vec2(p3.x, p12.y)) * w3.x * w12.y
           + mirrored(vec2(p12.x, p3.y)) * w12.x * w3.y;
    float total = w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y;
    return max(s / total, 0.0);
}

void main() {
    vec2 uv = v_uv + u_amount * shift(v_uv) * vec2(u_resolution.y / u_resolution.x, 1.0);
    // Where the warp squeezes the picture, one output pixel covers several of the input: average over it
    vec2 dx = dFdx(uv), dy = dFdy(uv);
    float stretch = max(length(dx * u_resolution), length(dy * u_resolution));
    float spread = clamp(stretch - 1.0, 0.0, 3.0);
    if (spread == 0.0) {
        fragColor = fetch(uv);
        return;
    }
    vec2 a = (dx * 0.375 + dy * 0.125) * spread, b = (dy * 0.375 - dx * 0.125) * spread;
    fragColor = 0.25 * (fetch(uv + a) + fetch(uv - a) + fetch(uv + b) + fetch(uv - b));
}
