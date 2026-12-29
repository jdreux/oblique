#version 330 core
in vec2 v_uv;
out vec4 fragColor;

uniform float u_level;
uniform int u_ramp;

void main() {
    fragColor = vec4(vec3(u_level * (u_ramp == 1 ? v_uv.x : 1.0)), 1.0);
}
