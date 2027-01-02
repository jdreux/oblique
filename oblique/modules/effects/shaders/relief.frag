#version 330 core
/*
relief.frag
Lights the height map with one lamp near the surface: soft diffuse light, gloss, cast shadow, and
darkness in the hollows. Seen straight from above.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_height;
uniform vec2 u_resolution;
uniform vec2 u_lamp;
uniform float u_lamp_height;
uniform float u_reach;
uniform float u_depth;
uniform float u_gloss;
uniform float u_shadow;
uniform float u_ground;
uniform float u_keep;
uniform float u_intensity;

const float PI = 3.14159265;

vec2 wide;

float high(vec2 p) { return texture(u_height, p / wide + 0.5).r * u_depth; }

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

void main() {
    wide = vec2(u_resolution.x / u_resolution.y, 1.0);
    vec2 p = (v_uv - 0.5) * wide;
    float e = max(1.0 / u_resolution.y, 1.0 / 900.0);
    float h = high(p);
    vec2 slope = vec2(high(p + vec2(e, 0)) - high(p - vec2(e, 0)), high(p + vec2(0, e)) - high(p - vec2(0, e))) / (2.0 * e);
    vec3 n = normalize(vec3(-slope, 1.0));

    vec3 at = vec3(p, h), lamp = vec3(u_lamp, u_depth + u_lamp_height);
    vec3 to = lamp - at;
    float far = length(to);
    vec3 l = to / far;

    // The shadow: how far the ridges on the way to the lamp stand above the ray, softer with distance
    float open = 1.0;
    if (u_shadow > 0.0 && u_depth > 0.0) {
        float reach = min((u_depth * 1.05 - h) / max(l.z, 1e-3), far);  // above that nothing is in the way
        float start = hash(gl_FragCoord.xy) * 0.6;
        for (int i = 0; i < 28; i++) {
            float s = (float(i) + 0.4 + start) / 28.6;
            s *= s * reach;
            vec3 q = at + l * s;
            open = min(open, 1.0 - clamp((high(q.xy) - q.z) / (0.006 + 0.22 * s), 0.0, 1.0));
        }
        open = mix(1.0, open, u_shadow);
    }
    // Hollows see less of the room
    float shut = 0.0;
    for (int i = 0; i < 8; i++) {
        float a = 2.0 * PI * (float(i) + 0.5) / 8.0;
        vec2 d = vec2(cos(a), sin(a));
        shut += max(high(p + d * 0.012) - h, 0.0) / 0.012 + max(high(p + d * 0.035) - h, 0.0) / 0.035;
    }
    float hollow = exp(-shut * 0.10);

    float fall = 1.0 / (1.0 + pow(far / u_reach, 2.0));
    fall *= fall;
    float facing = max(dot(n, l), 0.0);
    float light = 1.1 * facing * open * hollow * mix(1.0, 0.45, u_gloss);

    // GGX gloss, seen from straight above
    float rough = mix(0.65, 0.09, u_gloss), a2 = pow(rough, 4.0);
    vec3 half_ = normalize(l + vec3(0, 0, 1));
    float nh = max(dot(n, half_), 0.0), nv = max(n.z, 0.05);
    float d = nh * nh * (a2 - 1.0) + 1.0;
    float mirror = 0.05 + 0.95 * pow(1.0 - max(half_.z, 0.0), 5.0);
    float shine = a2 / (PI * d * d) * mirror * facing / (4.0 * nv * max(facing, 0.05)) * open;
    light += min(shine, 24.0) * mix(0.5, 1.6, u_gloss);
    light += 0.012 * hollow;  // a little of the room

    vec4 source = max(texture(u_input_texture, v_uv), 0.0);
    float peak = max(source.r, max(source.g, source.b));
    vec3 tint = mix(vec3(1.0), peak > 1e-5 ? source.rgb / peak : vec3(1.0), u_keep);
    float body = mix(smoothstep(0.02, 0.22, h / max(u_depth, 1e-5)), 1.0, u_ground);
    vec3 col = tint * light * fall * u_intensity * body * mix(1.0, sqrt(min(peak, 1.0)), 0.5 * u_keep);
    col += source.rgb * u_keep * 0.35;
    fragColor = vec4(col, 1.0);
}
