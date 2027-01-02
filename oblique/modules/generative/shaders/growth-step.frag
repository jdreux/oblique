#version 330 core
/*
growth-step.frag
One step of the Gray-Scott reaction. R is the food, G the tissue that eats it and makes more of itself,
B where the tissue is young. From projects/triptych/morphogen/grow.frag.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_state;
uniform sampler2D u_seed_texture;
uniform sampler2D u_wound_texture;
uniform vec2 u_resolution;
uniform vec2 u_rates;   // feed, kill
uniform bool u_spot;    // plant one spot, off the middle
uniform bool u_reset;
uniform bool u_first;   // of the steps of this frame: planting and cutting happen once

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

float light(sampler2D picture) { return dot(texture(picture, v_uv).rgb, vec3(0.2126, 0.7152, 0.0722)); }

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    last = ivec2(u_resolution) - 1;
    vec3 c = u_reset ? vec3(1.0, 0.0, 0.0) : at(p);
    vec2 next = c.rg;
    if (!u_reset) {
        ivec2 x = ivec2(1, 0), y = ivec2(0, 1);
        vec2 lap = (at(p + x).rg + at(p - x).rg + at(p + y).rg + at(p - y).rg) * 0.2
                 + (at(p + x + y).rg + at(p - x - y).rg + at(p + x - y).rg + at(p - x + y).rg) * 0.05 - c.rg;
        float eat = c.r * c.g * c.g;
        // The food is spread a little unevenly, or a colony would grow as a perfect diamond
        float feed = u_rates.x * (0.95 + 0.10 * noise(gl_FragCoord.xy / 46.0));
        next += vec2(1.0, 0.5) * lap + vec2(-eat + feed * (1.0 - c.r), eat - (feed + u_rates.y) * c.g);
    }
    if (u_first) {
        // Planted in small separate spots: one spot over a few cells wide eats all its food and dies
        vec2 cell = gl_FragCoord.xy / 13.0, id = floor(cell);
        vec2 middle = 0.5 + 0.3 * (vec2(hash(id), hash(id + 9.7)) - 0.5);
        float spot = smoothstep(0.36, 0.28, length(fract(cell) - middle));
        if (spot > 0.0) {
            // The brightest place near its middle decides for the whole spot, so a thin line plants round cells
            float most = 0.0;
            for (int i = 0; i < 25; i++) {
                vec2 o = (vec2(i % 5, i / 5) + 0.5) / 5.0;
                vec2 uv = (id + o) * 13.0 / u_resolution;
                most = max(most, dot(texture(u_seed_texture, uv).rgb, vec3(0.2126, 0.7152, 0.0722)));
            }
            spot *= smoothstep(0.1, 0.3, most);
        }
        if (u_spot && u_reset) {
            spot = smoothstep(5.5, 4.5, length(gl_FragCoord.xy - u_resolution * vec2(0.48, 0.52)));
        }
        if (spot > 0.0 && c.g < 0.1) next = mix(next, vec2(0.5, 0.25), spot);
        next = mix(next, vec2(1.0, 0.0), smoothstep(0.2, 0.5, light(u_wound_texture)));
    }
    float young = max(c.b * 0.995, clamp((next.g - c.g) * 90.0, 0.0, 1.0) * float(!u_reset && !u_first));
    fragColor = vec4(clamp(next, 0.0, 1.0), young, 1.0);
}
