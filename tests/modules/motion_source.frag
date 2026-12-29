#version 330 core
// A disc of u_color, or all of the frame when u_radius is negative. Used by the tests of the motion modules.
in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform vec2 u_center;   // in frame heights from the middle
uniform float u_radius;  // in frame heights
uniform vec3 u_color;

void main() {
    vec2 p = (v_uv - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0);
    float cover = u_radius < 0.0 ? 1.0 : step(length(p - u_center), u_radius);
    fragColor = vec4(u_color * cover, 1.0);
}
