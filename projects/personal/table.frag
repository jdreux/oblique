#version 330 core
/*
table.frag
The spectrum as a printed table: a column for each band, a row for each thirty-second, two figures in each cell.
A row is written where the last one ended, so nothing scrolls and every figure can be read. The loudest cell at a
kick is read out large, with hairlines to where it stands.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform sampler2D u_levels;  // column by row, 0 to 99; below 0 is not written yet
uniform ivec2 u_table;       // columns and rows in use
uniform int u_head;          // row being written
uniform ivec3 u_found;       // column, row and level of the cell that is read out
uniform ivec4 u_plate;       // its large figures: column and row of the lower left cell, size of a dot, inverted

#include "../precise/pixel.glsl"

const ivec2 CELL = ivec2(20, 14);
const vec3 RED = vec3(1.0, 0.0, 0.06);

// Two figures drawn in dots of a given size, from the lower left corner
float number(int value, ivec2 at, int size) {
    if (at.x < 0 || at.y < 0) return 0.0;
    ivec2 dot_ = at / size;
    return dot_.x < 4 ? digit(value / 10, dot_) : digit(value % 10, dot_ - ivec2(4, 0));
}

void main() {
    float unit = unit_px(u_resolution);
    // Rows are written from the top of the frame down
    ivec2 at = ivec2(floor(gl_FragCoord.x / unit), floor((u_resolution.y - gl_FragCoord.y) / unit));
    ivec2 cell = at / CELL;
    ivec2 in_cell = ivec2(at.x % CELL.x, CELL.y - 1 - at.y % CELL.y);
    vec3 col = vec3(0.0);

    float level = cell.x < u_table.x && cell.y < u_table.y ? texelFetch(u_levels, cell, 0).r : -1.0;
    if (level >= 0.0) {
        int value = int(level + 0.5);
        float ink = number(value, in_cell - ivec2(3, 2), 2);
        if (value >= 75) {
            bool box = in_cell.x < CELL.x - 1 && in_cell.y < CELL.y - 1;
            col = vec3(box ? 1.0 - ink : 0.0);
        } else if (value >= 8) {
            col = vec3(ink * (value >= 50 ? 1.0 : value >= 25 ? 0.62 : 0.34));
        } else {
            col = vec3(in_cell.x >= 9 && in_cell.x < 11 && in_cell.y >= 6 && in_cell.y < 8 ? 0.3 : 0.0);
        }
    }
    if (at.y / CELL.y == u_head) col = vec3(in_cell.y == CELL.y / 2 ? 1.0 : 0.0);

    if (u_found.z >= 0) {
        ivec2 from = u_found.xy * CELL, to = from + CELL - 1;
        // Hairlines are 2 units, as video keeps colour at half size
        bool across = at.y >= from.y - 2 && at.y < from.y || at.y >= to.y && at.y < to.y + 2;
        bool down = at.x >= from.x - 2 && at.x < from.x || at.x >= to.x && at.x < to.x + 2;
        if (across || down) col = RED;

        ivec2 origin = u_plate.xy * CELL;
        int size = u_plate.z;
        ivec2 extent = ivec2(((9 * size + CELL.x - 1) / CELL.x) * CELL.x, ((7 * size + CELL.y - 1) / CELL.y) * CELL.y);
        ivec2 on = at - origin;
        if (all(greaterThanEqual(on, ivec2(0))) && all(lessThan(on, extent))) {
            float ink = number(u_found.z, ivec2(on.x, extent.y - 1 - on.y) - (extent - ivec2(7, 5) * size) / 2, size);
            col = vec3(u_plate.w == 1 ? 1.0 - ink : ink);
        }
    }
    fragColor = vec4(col, 1.0);
}
