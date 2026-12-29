#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;

void main() {
    fragColor = vec4(v_uv * 0.6, min(u_time, 0.0) + 0.2, 1.0);
}
