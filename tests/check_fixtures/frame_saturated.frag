#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;

void main() {
    // The right half is white; the left half moves.
    fragColor = v_uv.x > 0.5 ? vec4(1.0) : vec4(vec3(fract(v_uv.x * 4.0 + u_time * 0.3)), 1.0);
}
