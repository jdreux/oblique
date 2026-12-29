#version 330 core
out vec4 fragColor;
uniform float u_time;

void main() {
    fragColor = vec4(vec3(min(u_time, 0.0)), 1.0);
}
