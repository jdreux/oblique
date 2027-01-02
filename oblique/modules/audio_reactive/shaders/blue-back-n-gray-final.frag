#version 330 core
/*
BlueBackNGray: thin grey rings on white, cut into vertical strips that are shifted up or down.
Sizes in pixels are for a frame 900 pixels high.
*/
uniform vec2 u_resolution;
uniform int u_n_circles;
uniform float u_mod_depth;
uniform float u_audio_level;
uniform float u_strip_offset;

in vec2 v_uv;
out vec4 fragColor;

const vec3 BORDER_COLOR = vec3(0.3);
const float RING_WIDTH = 0.005;        // in units of circle diameter
const float STRIP_WIDTH = 40.0;        // pixels
const float BREAKS = 6.0;              // horizontal breaks per strip
const float BREAK_OFFSET_SCALE = 10.0;

void main() {
    float scale = u_resolution.y / 900.0;
    float strip = floor(v_uv.x * u_resolution.x / (STRIP_WIDTH * scale) + 1e-4);
    float part = floor(v_uv.y * BREAKS);
    float direction = mod(strip, 2.0) * 2.0 - 1.0;
    float factor = fract(sin(strip * 17.0 + part * 31.0) * 43758.5453) * 2.0 - 1.0;
    float offset = u_strip_offset * (direction + factor * BREAK_OFFSET_SCALE) / 900.0;

    // Distance to the centre, as a diameter. Its change over one pixel sizes the antialiasing.
    vec2 st = vec2(v_uv.x, fract(v_uv.y + offset)) - 0.5;
    float d = 2.0 * length(st);
    float px = max(2.0 * length(st / max(length(st), 1e-5) / u_resolution), 1e-6);

    vec3 color = vec3(1.0);
    int count = max(u_n_circles, 1);
    for (int i = 0; i < count; ++i) {
        float radius = mix(0.9, 0.1, float(i) / float(max(count - 1, 1)))
                     + u_mod_depth * u_audio_level * 0.08;
        // The part of this pixel that the ring covers
        float away = d - radius;
        float cover = max(min(away + 0.5 * px, 0.5 * RING_WIDTH) - max(away - 0.5 * px, -0.5 * RING_WIDTH), 0.0) / px;
        color = mix(color, BORDER_COLOR, cover);
    }
    fragColor = vec4(color, 1.0);
}
