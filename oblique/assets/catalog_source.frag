#version 330 core
// The test card of the module catalogue: colour bars, a grid, a ramp and moving shapes.
uniform vec2 u_resolution;
uniform float u_time;
uniform int u_variant;  // 1: a diagonal gradient with rings, the second input of a two-input module
uniform int u_linear;   // 1: in linear light with a ring brighter than white, for modules that work in it

out vec4 fragColor;

#include "../shaders/colour.glsl"

vec3 card(vec2 uv, vec2 p) {
    float bar = floor(uv.x * 7.0);
    vec3 colour = vec3(0.04);
    if (uv.y > 0.72) colour = 0.8 * vec3(mod(floor(bar / 2.0), 2.0), mod(floor(bar / 4.0), 2.0), mod(bar, 2.0));
    if (uv.y < 0.14) colour = vec3(uv.x);
    vec2 line = abs(fract(p * 6.0) - 0.5);
    colour = max(colour, vec3(0.28) * step(0.47, max(line.x, line.y)));

    vec2 ball = vec2(0.55 * sin(u_time * 1.3), 0.18 * cos(u_time * 2.1));
    colour = mix(colour, vec3(1.0, 0.45, 0.1), 1.0 - smoothstep(0.13, 0.137, length(p - ball)));

    float a = u_time * 0.9;
    vec2 q = mat2(cos(a), sin(a), -sin(a), cos(a)) * (p - vec2(-0.5, -0.05));
    colour = mix(colour, vec3(0.1, 0.8, 0.9), 1.0 - smoothstep(0.11, 0.115, max(abs(q.x), abs(q.y))));

    float ring = abs(length(p - vec2(0.5, 0.0)) - 0.2);
    colour = mix(colour, vec3(1.0), 1.0 - smoothstep(0.012, 0.018, ring));
    return colour;
}

void main() {
    vec2 uv = gl_FragCoord.xy / u_resolution;
    vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution) / u_resolution.y;
    if (u_variant == 1) {
        float rings = 0.5 + 0.5 * sin(length(p) * 30.0 - u_time * 3.0);
        fragColor = vec4(mix(vec3(0.05, 0.0, 0.35), vec3(0.9, 0.2, 0.4), uv.x * uv.y) + 0.25 * rings, 1.0);
        return;
    }
    vec3 colour = card(uv, p);
    if (u_linear == 1) {
        float ring = 1.0 - smoothstep(0.012, 0.018, abs(length(p - vec2(0.5, 0.0)) - 0.2));
        colour = srgb_to_linear(colour) * (1.0 + 3.0 * ring);
    }
    fragColor = vec4(colour, 1.0);
}
