#version 330 core
/*
history.frag
A cell for each number of the table, the first row at the top. What is not written yet stays below zero.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_levels;
uniform ivec2 u_frame;
uniform ivec2 u_cell;

void main() {
    ivec2 at = ivec2(v_uv.x * float(u_frame.x), (1.0 - v_uv.y) * float(u_frame.y));
    fragColor = vec4(vec3(texelFetch(u_levels, at / u_cell, 0).r), 1.0);
}
