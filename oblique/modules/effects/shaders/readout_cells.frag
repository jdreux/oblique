#version 330 core
/*
readout_cells.frag
One pixel to a cell of the picture, the first row at the bottom of this one: how bright it is, and was a frame ago.
*/
out vec4 fragColor;

uniform sampler2D u_values_texture;
uniform sampler2D u_previous;
uniform ivec2 u_frame;
uniform ivec2 u_cell;

#include "../../../shaders/cells.glsl"

void main() {
    ivec2 which = ivec2(gl_FragCoord.xy);
    float now = cell_level(u_values_texture, which, u_cell, u_frame);
    fragColor = vec4(now, texelFetch(u_previous, which, 0).r, 0.0, 1.0);
}
