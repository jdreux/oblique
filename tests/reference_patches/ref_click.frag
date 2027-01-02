#version 330 core

uniform vec2 u_resolution;
uniform float u_flash;  // brightness of the field
uniform float u_since;  // time since the last click, as a share of the gap between clicks

out vec4 fragColor;

void main() {
    vec2 uv = gl_FragCoord.xy / u_resolution;
    float level = uv.y < 0.1 ? step(uv.x, u_since) : u_flash;
    fragColor = vec4(vec3(level), 1.0);
}
