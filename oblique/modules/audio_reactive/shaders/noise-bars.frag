#version 330 core
/*
Noise bars: 32 rows of black bars on white, each row underlined by a white divider.

The edges of the bars sit at even steps along a row, and each edge wanders around its own step.
Edges 2k and 2k + 1 hold bar k: where they cross, the bar closes, and where two bars meet, they
join. What a pixel shows is how much of it the bars cover, worked out from the edges, so the
picture is sharp and the same at any size.
*/
uniform vec2 u_resolution;
uniform float u_time;

out vec4 fragColor;

const float ROWS = 32.0;
const float DIVIDER = 0.15;  // share of a row's height
const float EDGES = 88.0;    // steps across the picture
const float REACH = 0.95;    // how far an edge wanders, in steps; under 1, so bars keep their order
const float PACE = 1.1;      // how often a second an edge heads for a new place

// A number from 0 to 1 for an edge, a row and a moment.
float chance(int edge, int row, int moment) {
    uint h = uint(edge) * 0x9E3779B1u ^ uint(row) * 0x85EBCA77u ^ uint(moment) * 0xC2B2AE3Du;
    h = (h ^ (h >> 15)) * 0x2C1B3C6Du;
    h = (h ^ (h >> 12)) * 0x297A2D39u;
    return float((h ^ (h >> 15)) >> 8) / 16777215.0;
}

// Where an edge is, in steps from the left. Each edge turns at its own moments.
float edge_at(int edge, int row) {
    float clock = u_time * PACE + chance(edge, row, -1);
    int moment = int(floor(clock));
    float place = mix(chance(edge, row, moment), chance(edge, row, moment + 1),
                      smoothstep(0.0, 1.0, fract(clock)));
    return float(edge) + REACH * (2.0 * place - 1.0);
}

// The part of the stretch from lo to hi, in steps, that the bars of a row cover.
float covered(int row, float lo, float hi) {
    float sum = 0.0;
    float done = lo;  // everything left of this is counted, so joined bars count once
    int last = int(floor(hi * 0.5)) + 1;
    for (int bar = int(floor(lo * 0.5)) - 1; bar <= last; bar++) {
        float from = max(edge_at(2 * bar, row), done);
        float to = min(edge_at(2 * bar + 1, row), hi);
        if (to > from) {
            sum += to - from;
            done = to;
        }
    }
    return sum / (hi - lo);
}

void main() {
    vec2 lo = (gl_FragCoord.xy - 0.5) / u_resolution * vec2(EDGES, ROWS);
    vec2 hi = (gl_FragCoord.xy + 0.5) / u_resolution * vec2(EDGES, ROWS);
    float black = 0.0;
    for (int row = int(floor(lo.y)); float(row) < hi.y; row++) {
        float height = min(hi.y, float(row) + 1.0) - max(lo.y, float(row) + DIVIDER);
        if (height > 0.0) {
            black += height * covered(row, lo.x, hi.x);
        }
    }
    fragColor = vec4(vec3(1.0 - black / (hi.y - lo.y)), 1.0);
}
