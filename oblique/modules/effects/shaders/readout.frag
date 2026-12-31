#version 330 core
/*
readout.frag
The picture, with hairlines to the cell that was found and its number in large figures.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_frame;
uniform sampler2D u_input_texture;
uniform sampler2D u_found;  // one pixel: column, row, level, whether there is one
uniform ivec2 u_cell;       // units
uniform int u_size;         // of a dot of the large figures, in units
uniform ivec2 u_place;      // middle of the large figures, in units from the lower left corner
uniform int u_invert;
uniform int u_line;         // units
uniform vec3 u_color;
uniform int u_show;

#include "../../../shaders/units.glsl"
#include "../../../shaders/cells.glsl"

vec3 drawn(ivec2 at) {
    vec3 col = textureLod(u_input_texture, (vec2(at) + 0.5) / vec2(u_frame), 0.0).rgb;
    vec4 found = texelFetch(u_found, ivec2(0), 0);
    if (u_show == 0 || found.w < 0.5) return col;

    ivec2 p = ivec2(at.x, u_frame.y - 1 - at.y);  // from the upper left corner, as cells are counted
    if (u_size > 0) {
        // A plate of whole cells, so that no figure of a table under it is cut
        ivec2 extent = (ivec2(9, 7) * u_size + u_cell - 1) / u_cell * u_cell;
        ivec2 on = p - (ivec2(u_place.x, u_frame.y - u_place.y) - extent / 2) / u_cell * u_cell;
        if (all(greaterThanEqual(on, ivec2(0))) && all(lessThan(on, extent))) {
            ivec2 dot_ = ivec2(on.x, extent.y - 1 - on.y) - (extent - ivec2(7, 5) * u_size) / 2;
            float ink = number(int(clamp(found.z, 0.0, 1.0) * 99.0 + 0.5), dot_, u_size);
            return vec3(u_invert == 1 ? 1.0 - ink : ink);
        }
    }
    ivec2 from = ivec2(found.xy) * u_cell, to = from + u_cell - 1;
    bool across = p.y >= from.y - u_line && p.y < from.y || p.y >= to.y && p.y < to.y + u_line;
    bool down = p.x >= from.x - u_line && p.x < from.x || p.x >= to.x && p.x < to.x + u_line;
    return across || down ? u_color : col;
}
