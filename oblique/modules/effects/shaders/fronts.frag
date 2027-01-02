#version 330 core
/*
fronts.frag
Light of the wave fronts at this place, as itself or on the input. Linear.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_distance_texture;
uniform vec2 u_resolution;
uniform bool u_has_input;
uniform bool u_has_distance;
uniform float u_ages[8];
uniform vec2 u_center;
uniform float u_speed;
uniform float u_width;     // lengths in frame heights
uniform float u_tail;
uniform float u_fade;
uniform float u_rest;
uniform float u_intensity;

void main() {
    float far;
    if (u_has_distance) {
        far = dot(max(texture(u_distance_texture, v_uv).rgb, 0.0), vec3(0.2126, 0.7152, 0.0722));
    } else {
        vec2 p = (v_uv - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0);
        far = length(p - u_center);
    }
    float half_ = max(0.5 * u_width, 0.75 / u_resolution.y);
    float light = 0.0;
    for (int i = 0; i < 8; i++) {
        float age = u_ages[i];
        if (age < 0.0 || age > 30.0) continue;
        float x = age * u_speed - far;            // how far the front is past this place
        float front = exp(-x * x / (half_ * half_));
        if (x > 0.0 && u_tail > 0.0) front = max(front, 0.45 * exp(-x / u_tail));
        light += front * exp(-u_fade * age);
    }
    light *= u_intensity;
    vec4 source = u_has_input ? texture(u_input_texture, v_uv) : vec4(1.0);
    float gain = light + (u_has_input ? u_rest : 0.0);
    fragColor = vec4(max(source.rgb, 0.0) * gain, clamp(source.a * gain, 0.0, 1.0));
}
