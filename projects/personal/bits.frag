#version 330 core
/*
bits.frag
The last instants of the sound, one sample to a column, written out in binary. The rows by the middle line hold the
sign and the highest bits, those at the edges the lowest. Left channel above the line, right channel below.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform sampler2D u_samples;  // one row: left, right, from -1 to 1
uniform int u_depth;          // bits shown, the sign included
uniform float u_taper;        // height of a row over that of the one before it
uniform float u_gap;          // units of black between rows

#include "../precise/pixel.glsl"

void main() {
    float unit = unit_px(u_resolution);
    ivec2 at = ivec2(floor((gl_FragCoord.xy - vec2(0.0, floor(0.5 * u_resolution.y))) / unit));
    bool below = at.y < 0;
    int y = below ? -at.y - 1 : at.y;
    float half_height = floor(0.5 * u_resolution.y / unit);

    // Which row: heights shrink outward by u_taper, and their edges are whole units
    float total = 0.0, h = 1.0;
    for (int k = 0; k < u_depth; k++) { total += h; h *= u_taper; }
    float edge = 0.0, low = 0.0, high = 0.0;
    int row = -1;
    h = half_height / total;
    for (int k = 0; k < u_depth; k++) {
        low = floor(edge + 0.5);
        edge += h;
        high = floor(edge + 0.5);
        if (float(y) >= low && float(y) < high) { row = k; break; }
        h *= u_taper;
    }
    if (row < 0 || float(y) < low + (row == 0 ? 0.5 * u_gap : u_gap)) {
        fragColor = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }

    vec2 both = texelFetch(u_samples, ivec2(at.x, 0), 0).rg;
    float s = below ? both.g : both.r;
    int steps = 1 << (u_depth - 1);
    int size = int(min(abs(s), 0.99999) * float(steps));
    size ^= size >> 1;  // Gray code: from one value to the next a single bit changes, so slopes draw clean bars
    int bit = row == 0 ? int(s * float(steps) >= 1.0) : (size >> (u_depth - 1 - row)) & 1;
    fragColor = vec4(vec3(float(bit)), 1.0);
}
