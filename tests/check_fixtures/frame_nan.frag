#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;

void main() {
    float zero = u_time * 0.0;
    float red = v_uv.x < 0.1 ? zero / zero : fract(v_uv.x + u_time * 0.2) * 0.6;
    fragColor = vec4(red, 0.2, v_uv.y * 0.5, 1.0);
}
