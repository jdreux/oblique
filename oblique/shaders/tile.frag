#version 330 core

// A module's picture made small for the light path, with its top row first, as an image is stored.

#include "colour.glsl"

uniform sampler2D u_texture;
uniform vec2 u_size;    // of the small picture, in pixels
uniform int u_develop;  // 1: linear light, shown through the curve that light_path.to_bytes uses

in vec2 v_uv;
out vec4 fragColor;

void main() {
    vec2 uv = vec2(v_uv.x, 1.0 - v_uv.y);
    ivec2 taps = clamp(ivec2(ceil(vec2(textureSize(u_texture, 0)) / u_size)), ivec2(1), ivec2(8));
    vec3 light = vec3(0.0);
    for (int y = 0; y < taps.y; y++) {
        for (int x = 0; x < taps.x; x++) {
            vec2 offset = (vec2(x, y) + 0.5) / vec2(taps) - 0.5;
            vec3 part = textureLod(u_texture, uv + offset / u_size, 0.0).rgb;
            light += mix(clamp(part, 0.0, 1e4), vec3(0.0), isnan(part));
        }
    }
    light /= float(taps.x * taps.y);
    if (u_develop == 1) light = linear_to_srgb(tonemap_aces(light));
    fragColor = vec4(clamp(light, 0.0, 1.0), 1.0);
}
