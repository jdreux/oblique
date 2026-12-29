#version 330 core
/*
flow-field.frag
Shows the dye of flow-field-sim.frag at the size of the frame.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_dye;

void main() {
    vec3 c = texture(u_dye, v_uv).rgb;
    fragColor = vec4(c, clamp(max(c.r, max(c.g, c.b)), 0.0, 1.0));
}
