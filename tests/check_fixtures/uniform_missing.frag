#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;
uniform float u_forgotten;

void main() {
    fragColor = vec4(fract(v_uv.x + u_time * 0.2) * 0.6, u_forgotten + 0.2, v_uv.y * 0.5, 1.0);
}
