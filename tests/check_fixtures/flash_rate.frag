#version 330 core
out vec4 fragColor;
uniform float u_time;

void main() {
    // Four flashes a second.
    fragColor = vec4(vec3(fract(u_time * 4.0) < 0.5 ? 0.8 : 0.1), 1.0);
}
