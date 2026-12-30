#version 330 core
/*
waveform.frag
One sample to a column, from -1 to 1: the left channel in the upper half, the right one in the lower.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_samples;  // one row: left, right
uniform int u_columns;

void main() {
    vec2 both = texelFetch(u_samples, ivec2(int(v_uv.x * float(u_columns)), 0), 0).rg;
    fragColor = vec4(vec3(v_uv.y < 0.5 ? both.g : both.r), 1.0);
}
