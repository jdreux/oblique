#version 330 core
/*
points.frag
A picture printed in points that are either on or off. Each place has a number drawn by lot, and is lit where the
picture is brighter than that. The lots of a row run along it, each row at its own pace.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_frame;
uniform sampler2D u_input_texture;
uniform int u_size;      // units
uniform float u_run;     // points that an average row has moved
uniform int u_streak;    // which rows are struck
uniform float u_strike;  // how much brighter they are

#include "../../oblique/shaders/units.glsl"
#include "../../oblique/shaders/cells.glsl"

float lot(ivec2 p) {
    uint h = uint(p.x) * 0x9E3779B1u ^ uint(p.y) * 0x85EBCA77u;
    h = (h ^ (h >> 15)) * 0x2C1B3C6Du;
    h = (h ^ (h >> 12)) * 0x297A2D39u;
    return float((h ^ (h >> 15)) >> 8) / 16777216.0;
}

vec3 drawn(ivec2 at) {
    ivec2 which = at / u_size;
    vec2 seen = (vec2(which) + 0.5) * float(u_size) / vec2(u_frame);
    float light = level_of(textureLod(u_input_texture, min(seen, 1.0), 0.0).rgb);
    if (lot(ivec2(which.y, 9000 + u_streak)) < 0.05) light = light * (1.0 + u_strike) + 0.25 * sqrt(max(light, 0.0)) * u_strike;
    int moved = int(floor(u_run * (0.3 + 1.4 * lot(ivec2(which.y, 77)))));
    return vec3(lot(ivec2(which.x - moved, which.y)) < light ? 1.0 : 0.0);
}
