#version 330 core
/*
ratio.frag
Whole-number arithmetic, one sum to a cell: (x * x + shear * y * y) * step mod base. When step is near a simple
fraction of base the sums fall into circles or lattices, and between those they break up.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_cell;   // units
uniform ivec2 u_lit;    // units of a cell that are lit
uniform int u_step;
uniform int u_base;
uniform int u_shear;
uniform float u_share;  // of the sums that are lit
uniform vec2 u_center;  // units from the middle

#include "pixel.glsl"

void main() {
    float unit = unit_px(u_resolution);
    vec2 middle = floor(0.5 * u_resolution / unit) + u_center;
    ivec2 at = ivec2(floor(gl_FragCoord.xy / unit) - middle);
    ivec2 cell = ivec2(floor(vec2(at) / vec2(u_cell)));
    ivec2 dot_ = at - cell * u_cell;
    int x = abs(cell.x) % u_base, y = abs(cell.y) % u_base;
    int sum = ((x * x) % u_base + u_shear * ((y * y) % u_base)) % u_base;
    sum = (sum * (u_step % u_base)) % u_base;
    bool lit = float(sum) < u_share * float(u_base) && dot_.x < u_lit.x && dot_.y < u_lit.y;
    fragColor = vec4(vec3(lit ? 1.0 : 0.0), 1.0);
}
