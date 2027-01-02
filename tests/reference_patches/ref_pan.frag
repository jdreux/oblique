#version 330 core

uniform vec2 u_resolution;
uniform float u_offset;  // pan so far, as a share of the width

out vec4 fragColor;

void main() {
    float x = gl_FragCoord.x / u_resolution.x - u_offset;
    fragColor = vec4(vec3(step(0.75, fract(x * 8.0))), 1.0);
}
