#version 330 core
/*
ratio.frag
Whole-number arithmetic, one sum to a cell: (x * x + shear * y * y) * step mod base. When step is near a simple
fraction of base the sums fall into circles or lattices, and between those they break up.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_frame;
uniform sampler2D u_input_texture;  // white, or the picture that is printed
uniform ivec2 u_cell;    // units
uniform ivec2 u_gap;     // units of a cell that stay black
uniform ivec2 u_origin;  // units from the lower left corner
uniform int u_step;
uniform int u_base;
uniform int u_shear;
uniform float u_share;   // of the sums that are lit
uniform int u_raw;

#include "../../../shaders/units.glsl"
#include "../../../shaders/cells.glsl"

vec3 drawn(ivec2 at) {
    vec2 from = vec2(at - u_origin);
    ivec2 cell = ivec2(floor(from / vec2(u_cell)));
    ivec2 inside = at - u_origin - cell * u_cell;
    int x = abs(cell.x) % u_base, y = abs(cell.y) % u_base;
    int sum = ((x * x) % u_base + u_shear * ((y * y) % u_base)) % u_base;
    sum = (sum * u_step) % u_base;
    float rest = float(sum) / float(u_base);
    if (u_raw == 1) return vec3(rest);
    if (inside.x >= u_cell.x - u_gap.x || inside.y >= u_cell.y - u_gap.y) return vec3(0.0);
    // Read in squares of the narrow side, so that long bars are cut where the picture ends
    float grain = float(min(u_cell.x, u_cell.y));
    vec2 seen = vec2(u_origin) + (floor(from / grain) + 0.5) * grain;
    float light = level_of(textureLod(u_input_texture, clamp(seen / vec2(u_frame), 0.0, 1.0), 0.0).rgb);
    return vec3(rest < u_share * light ? 1.0 : 0.0);
}
