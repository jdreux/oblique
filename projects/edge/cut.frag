#version 330 core
/*
cut.frag
Prints on the lit side of one slanted line, or of four side by side, each with its line. On the dark side stand the
strings. Blocks along a line can change sides: each then shows what lies as far beyond the line.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform sampler2D u_input_texture;
uniform sampler2D u_second;
uniform sampler2D u_third;
uniform sampler2D u_fourth;
uniform int u_bands;          // 1 or 4
uniform float u_angle;        // radians
uniform float u_offset;       // lengths in frame heights
uniform float u_width;
uniform float u_breaks;       // share of the blocks at the line that change sides
uniform int u_pattern;
uniform float u_places[12];   // of the strings, from the line
uniform float u_widths[12];   // 0 for none
uniform float u_swing;        // where the strings are in their swing, in rounds

const float APART = 0.44;     // from one of the four lines to the next
const ivec2 BLOCK = ivec2(12, 36);  // blocks to a frame height

float lot(ivec3 p) {
    uint h = uint(p.x) * 0x9E3779B1u ^ uint(p.y) * 0x85EBCA77u ^ uint(p.z) * 0xC2B2AE3Du;
    h = (h ^ (h >> 15)) * 0x2C1B3C6Du;
    h = (h ^ (h >> 12)) * 0x297A2D39u;
    return float((h ^ (h >> 15)) >> 8) / 16777216.0;
}

vec2 along, lit;

float beyond(vec2 px) { return dot((px - 0.5 * u_resolution) / u_resolution.y, lit) - u_offset; }

float first() { return u_bands == 1 ? 0.0 : -1.5 * APART; }

// The line nearest to a place that lies so far to the lit side
float nearest(float far) {
    return u_bands == 1 ? 0.0 : first() + APART * clamp(floor((far - first()) / APART + 0.5), 0.0, 3.0);
}

vec3 print_at(vec2 px, float far) {
    if (far < first() || any(lessThan(px, vec2(0.0))) || any(greaterThanEqual(px, u_resolution))) return vec3(0.0);
    ivec2 at = ivec2(px);
    int band = u_bands == 1 ? 0 : clamp(int(floor((far - first()) / APART)), 0, 3);
    if (band == 0) return texelFetch(u_input_texture, at, 0).rgb;
    if (band == 1) return texelFetch(u_second, at, 0).rgb;
    if (band == 2) return texelFetch(u_third, at, 0).rgb;
    return texelFetch(u_fourth, at, 0).rgb;
}

float strings(float away, float x) {
    float light = 0.0;
    for (int i = 0; i < 12; i++) {
        if (u_widths[i] <= 0.0) continue;
        // Each swings as a string does, held at its ends, the higher ones in more parts
        float swing = sin(3.14159 * (x / 1.3 + 0.5) * float(1 + i)) * sin(6.28318 * u_swing * (1.0 + 0.13 * float(i)));
        float off = abs(away - u_places[i] - 0.7 * u_widths[i] * swing) * u_resolution.y;
        light = max(light, clamp(0.5 * u_widths[i] * u_resolution.y + 0.5 - off, 0.0, 1.0)
                           * min(u_widths[i] * u_resolution.y, 1.0));
    }
    return light;
}

void main() {
    along = vec2(cos(u_angle), sin(u_angle));
    lit = vec2(along.y, -along.x);
    vec2 px = gl_FragCoord.xy;
    float far = beyond(px);
    bool crossed = false;
    if (u_breaks > 0.0) {
        vec2 block = vec2(u_resolution.y) / vec2(BLOCK);
        vec2 middle = (floor(px / block) + 0.5) * block;
        float to = beyond(middle);
        to -= nearest(to);
        if (lot(ivec3(ivec2(middle / block), u_pattern)) < u_breaks * exp(-abs(to) / 0.16)) {
            crossed = true;
            px = floor(px - 2.0 * to * lit * u_resolution.y) + 0.5;  // whole pixels, so that the print stays sharp
            far = beyond(px);
        }
    }
    vec3 col = print_at(px, far);
    if (!crossed) {
        float off = abs(far - nearest(far)) * u_resolution.y;
        col = max(col, vec3(clamp(0.5 * u_width * u_resolution.y + 0.5 - off, 0.0, 1.0)));
        vec2 p = (px - 0.5 * u_resolution) / u_resolution.y;
        if (far < first()) col = max(col, vec3(strings(first() - far, dot(p, along))));
    }
    fragColor = vec4(col, 1.0);
}
