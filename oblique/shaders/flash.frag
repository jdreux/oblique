#version 330 core

uniform float u_flash;  // brightness of the whole picture

out vec4 fragColor;

void main() {
    fragColor = vec4(vec3(u_flash), 1.0);
}
