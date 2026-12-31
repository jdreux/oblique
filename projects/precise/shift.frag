#version 330 core
/*
shift.frag
One ruling of parallel lines, cut by squares inside squares. In each the ruling is turned a little further and drawn
a little heavier or lighter. No outline is drawn: a square shows only by what it does to the lines.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform float u_pitch;     // units from line to line
uniform int u_count;       // squares
uniform float u_size;      // half the side of the largest, in frame heights
uniform float u_shrink;    // of each to the next
uniform float u_turn;      // radians from the ruling of one square to that of the next
uniform float u_lean;      // radians from the sides of one square to those of the next
uniform vec2 u_center;     // frame heights from the middle
uniform float u_weight[12];  // share of the pitch that is lit, outside first

#include "pixel.glsl"

vec2 turned(vec2 p, float a) {
    float c = cos(a), s = sin(a);
    return vec2(c * p.x + s * p.y, c * p.y - s * p.x);
}

// Light of a ruling at p, in pixels, averaged over the pixel
float ruling(vec2 p, float angle, float pitch, float weight) {
    vec2 n = vec2(-sin(angle), cos(angle));
    float wide = max(abs(n.x) + abs(n.y), 1e-4);
    float d = abs(fract(dot(p, n) / pitch) - 0.5) * pitch;  // from the middle of the gap or line
    return clamp((d - 0.5 * pitch * (1.0 - weight)) / wide + 0.5, 0.0, 1.0);
}

void main() {
    float unit = unit_px(u_resolution);
    vec2 p = gl_FragCoord.xy - floor(0.5 * u_resolution) - floor(u_center * u_resolution.y);
    float pitch = u_pitch * unit;
    p += 0.5 * mod(unit, 2.0);  // a line one unit wide fills its pixels, and not two halves
    float light = ruling(p, 0.0, pitch, u_weight[0]);
    float size = u_size * u_resolution.y;
    for (int k = 1; k <= u_count; k++) {
        vec2 q = abs(turned(p, float(k) * u_lean));
        float inside = clamp(size - max(q.x, q.y) + 0.5, 0.0, 1.0);
        if (inside <= 0.0) break;
        light = mix(light, ruling(p, float(k) * u_turn, pitch, u_weight[k]), inside);
        size *= u_shrink;
    }
    // Light adds up in linear light, and a screen wants it encoded
    fragColor = vec4(vec3(light <= 0.0031308 ? light * 12.92 : 1.055 * pow(light, 1.0 / 2.4) - 0.055), 1.0);
}
