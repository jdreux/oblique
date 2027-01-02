#version 330 core
/*
bits.frag
A picture written out in binary, one number to a column. The rows by the middle line of a strip hold the highest
bits, those at its edges the lowest. Above the line is what the picture shows in the upper half, below it the lower.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform ivec2 u_frame;
uniform sampler2D u_input_texture;
uniform int u_depth;    // rows
uniform int u_strips;
uniform int u_column;   // units
uniform float u_taper;  // height of a row over that of the one before it
uniform int u_gap;      // units of black between rows
uniform float u_gain;
uniform int u_signed;

#include "../../../shaders/units.glsl"
#include "../../../shaders/cells.glsl"

vec3 drawn(ivec2 at) {
    int strip = min(at.y * u_strips / u_frame.y, u_strips - 1);
    int low_edge = (strip * u_frame.y + u_strips - 1) / u_strips;
    int high_edge = ((strip + 1) * u_frame.y + u_strips - 1) / u_strips;
    int middle = (low_edge + high_edge) / 2;
    bool below = at.y < middle;
    int y = below ? middle - 1 - at.y : at.y - middle;

    // Which row: heights shrink outward by u_taper, and their edges are whole units
    float total = 0.0, h = 1.0;
    for (int k = 0; k < u_depth; k++) { total += h; h *= u_taper; }
    float edge = 0.0, low = 0.0, high = 0.0;
    int row = -1;
    h = float((high_edge - low_edge) / 2) / total;
    for (int k = 0; k < u_depth; k++) {
        low = floor(edge + 0.5);
        edge += h;
        high = floor(edge + 0.5);
        if (float(y) >= low && float(y) < high) { row = k; break; }
        h *= u_taper;
    }
    if (row < 0 || float(y) < low + float(row == 0 ? u_gap / 2 : u_gap)) return vec3(0.0);

    vec2 line = vec2(float(at.x / u_column * u_column) + 0.5 * float(u_column),
                     mix(float(low_edge), float(high_edge), below ? 0.25 : 0.75));
    float v = u_gain * level_of(textureLod(u_input_texture, line / vec2(u_frame), 0.0).rgb);
    int bits = u_depth - u_signed;
    float steps = float(1 << bits);
    if (u_signed == 1) {
        if (row == 0) return vec3(v * steps >= 1.0 ? 1.0 : 0.0);
        v = abs(v);
    }
    int size = int(clamp(v, 0.0, 0.99999) * steps);
    size ^= size >> 1;  // Gray code: from one value to the next a single bit changes, so slopes draw clean bars
    return vec3(float((size >> (u_depth - 1 - row)) & 1));
}
