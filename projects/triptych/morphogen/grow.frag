#version 330 core
/*
grow.frag
One step of the Gray-Scott reaction on the skin of a sphere. R is the food, G the substance that eats it
and makes more of itself, B an excitation that runs over the skin and dies away.
The skin is laid out flat around the point that faces the viewer at rest (equal areas), so the far side
is stretched near the rim of the map and never shown.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_state;
uniform vec2 u_resolution;
uniform float u_feed;
uniform float u_kill;
uniform vec3 u_seed;      // where the first cell is planted, and its radius
uniform vec4 u_wound;     // where tissue is taken away: x, y, radius, how much
uniform float u_reset;    // 1 on the first step

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

float noise(vec2 p) {
    vec2 i = floor(p), f = p - i;
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + 1.0), f.x), f.y);
}

ivec2 last;

vec3 at(ivec2 p) { return texelFetch(u_state, clamp(p, ivec2(0), last), 0).rgb; }

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    last = ivec2(u_resolution) - 1;
    if (u_reset > 0.5) {
        fragColor = vec4(1.0, 0.0, 0.0, 1.0);
        if (length(v_uv - u_seed.xy) < u_seed.z) fragColor.rg = vec2(0.5, 0.25);
        return;
    }
    vec3 c = at(p);
    ivec2 x = ivec2(1, 0), y = ivec2(0, 1);
    vec2 lap = (at(p + x).rg + at(p - x).rg + at(p + y).rg + at(p - y).rg) * 0.2
             + (at(p + x + y).rg + at(p - x - y).rg + at(p + x - y).rg + at(p - x + y).rg) * 0.05 - c.rg;

    float eat = c.r * c.g * c.g;
    // The food is spread a little unevenly, or the colony would grow as a perfect diamond
    float feed = u_feed * (0.95 + 0.10 * noise(v_uv * 11.0));
    vec2 next = c.rg + vec2(1.0, 0.5) * lap + vec2(-eat + feed * (1.0 - c.r), eat - (feed + u_kill) * c.g);
    // A wound: the tissue is gone, and grows in again from the edge
    if (u_wound.w > 0.0) {
        float d = length(v_uv - u_wound.xy) * (1.0 + 0.5 * noise(v_uv * 40.0));
        next = mix(next, vec2(1.0, 0.0), u_wound.w * smoothstep(u_wound.z, u_wound.z * 0.8, d));
    }
    // Where the substance is gaining, the tissue is young
    float young = max(c.b * 0.995, clamp((next.g - c.g) * 90.0, 0.0, 1.0));
    fragColor = vec4(clamp(next, 0.0, 1.0), young, 1.0);
}
