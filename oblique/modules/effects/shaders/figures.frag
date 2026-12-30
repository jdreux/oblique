#version 330 core
/*
figures.frag
A picture as a printed table: two figures in each cell say how bright it is there, from 00 to 99.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_frame;
uniform sampler2D u_input_texture;
uniform ivec2 u_cell;  // units
uniform float u_gain;
uniform float u_floor;
uniform float u_reverse;
uniform float u_depth;

#include "../../../shaders/units.glsl"
#include "../../../shaders/cells.glsl"

vec3 drawn(ivec2 at) {
    ivec2 inside;
    ivec2 which = cell_at(at, u_cell, u_frame, inside);
    float level = cell_level(u_input_texture, which, u_cell, u_frame) * u_gain;
    if (level < 0.0) return vec3(0.0);

    int value = int(min(level, 1.0) * 99.0 + 0.5);
    int size = max(min(u_cell.x / 10, u_cell.y / 7), 1);  // of a dot
    ivec2 from = inside - (u_cell - ivec2(7, 5) * size) / 2;
    if (level < u_floor) {
        ivec2 off = inside - (u_cell - size) / 2;
        bool dot_ = off.x >= 0 && off.y >= 0 && off.x < size && off.y < size;
        return vec3(dot_ ? mix(1.0, 0.3, u_depth) : 0.0);
    }
    float ink = number(value, from, size);
    if (level >= u_reverse) return vec3(inside.x < u_cell.x - 1 && inside.y < u_cell.y - 1 ? 1.0 - ink : 0.0);
    return vec3(ink * mix(1.0, value >= 50 ? 1.0 : value >= 25 ? 0.62 : 0.34, u_depth));
}
