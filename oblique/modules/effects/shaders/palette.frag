#version 330 core
/*
palette.frag
Gives each pixel the hue of the palette at its brightness, and keeps the brightness. Linear in and out.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec3 u_stops[5];    // hues at a brightness of 1
uniform int u_stop_count;
uniform float u_shift;
uniform float u_contrast;
uniform float u_mix;

#include "../../../shaders/colour.glsl"

void main() {
    vec4 source = texture(u_input_texture, v_uv);
    vec3 col = max(source.rgb, 0.0);
    float light = luma(col);

    // The place in the palette follows brightness as the eye sees it
    float place = linear_to_srgb(vec3(min(light, 1.0))).r;
    place = clamp((place - 0.5) * u_contrast + 0.5, 0.0, 1.0) + u_shift;
    place = 1.0 - abs(mod(place, 2.0) - 1.0);  // turns back at the ends, so a moving shift never jumps

    float at = place * float(u_stop_count - 1);
    int i = min(int(at), u_stop_count - 2);
    vec3 toned = mix(u_stops[i], u_stops[i + 1], at - float(i)) * light;

    // A strong hue can ask one channel for more than a screen has: fade towards grey of the same brightness
    float peak = max(toned.r, max(toned.g, toned.b));
    float limit = max(1.0, 2.0 * light);
    if (peak > limit) toned = mix(vec3(light), toned, (limit - light) / (peak - light));

    fragColor = vec4(mix(source.rgb, toned, u_mix), source.a);
}
