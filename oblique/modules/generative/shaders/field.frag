#version 330 core
/*
field.frag
Layers of gradient noise in space and time, or of round cells, as linear light from 0 to 1.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform int u_kind;       // 0 cloud, 1 vein, 2 grain
uniform float u_scale;
uniform float u_detail;
uniform float u_rough;
uniform float u_stretch;
uniform float u_angle;
uniform float u_warp;
uniform float u_level;
uniform float u_contrast;
uniform float u_phase;
uniform vec2 u_drift;
uniform float u_intensity;

vec3 hash3(vec3 p) {
    p = fract(p * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yxz + 33.33);
    return fract((p.xxy + p.yxx) * p.zyx);
}

float corner(vec3 i, vec3 f, vec3 o) {
    return dot(hash3(i + o) * 2.0 - 1.0, f - o);
}

// Gradient noise, about -0.7 to 0.7. Value noise is cheaper but shows its square cells.
float gnoise(vec3 p) {
    vec3 i = floor(p), f = p - i;
    vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(mix(mix(corner(i, f, vec3(0, 0, 0)), corner(i, f, vec3(1, 0, 0)), u.x),
                   mix(corner(i, f, vec3(0, 1, 0)), corner(i, f, vec3(1, 1, 0)), u.x), u.y),
               mix(mix(corner(i, f, vec3(0, 0, 1)), corner(i, f, vec3(1, 0, 1)), u.x),
                   mix(corner(i, f, vec3(0, 1, 1)), corner(i, f, vec3(1, 1, 1)), u.x), u.y), u.z);
}

// A round cell in every square of a jittered lattice, brightest at its middle
float cells(vec2 p, float time) {
    vec2 i = floor(p), f = p - i;
    float near = 1.0;
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            vec2 o = vec2(x, y);
            vec3 h = hash3(vec3(i + o, 7.0));
            vec2 at = o + 0.5 + 0.38 * sin(time * (0.6 + h.z) + 6.2831853 * h.xy);
            near = min(near, length(f - at) / (0.55 + 0.45 * h.z));
        }
    }
    return 1.0 - near;
}

const mat2 TURN = mat2(0.80, 0.60, -0.60, 0.80);

float layers(vec2 p, float time, float per_pixel) {
    float sum = 0.0, weight = 0.0, amp = 1.0, carry = 1.0;
    float gain = mix(0.25, 0.85, u_rough);
    for (int i = 0; i < 8; i++) {
        // The last layer fades in, and one finer than two pixels would only shimmer
        float keep = clamp(u_detail - float(i), 0.0, 1.0) * (1.0 - smoothstep(0.3, 0.6, per_pixel));
        if (keep <= 0.0) break;
        vec3 q = vec3(p + float(i) * 17.3, time * (1.0 + 0.35 * float(i)));
        float n;
        if (u_kind == 1) {
            n = max(1.0 - abs(gnoise(q)) * 3.0, 0.0);
            n *= n * n * carry;                   // finer ridges grow only on the coarser ones
            carry = clamp(n * 2.0, 0.0, 1.0);
        } else if (u_kind == 2) {
            n = cells(q.xy, q.z * 3.0);
        } else {
            n = 0.5 + 0.85 * gnoise(q);
        }
        sum += n * amp * keep;
        weight += amp * keep;
        amp *= gain;
        per_pixel *= 2.03;
        p = TURN * p * 2.03;
    }
    return sum / max(weight, 1e-4);
}

void main() {
    float px = 1.0 / u_resolution.y;
    vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution) * px - u_drift;
    float a = radians(u_angle);
    p = mat2(cos(a), -sin(a), sin(a), cos(a)) * p;
    p.x /= u_stretch;
    p *= u_scale;
    if (u_warp > 0.0) {
        vec2 bend = vec2(gnoise(vec3(p * 0.8 + 3.1, u_phase * 0.7)), gnoise(vec3(p * 0.8 + 41.7, u_phase * 0.7)));
        bend += 0.5 * vec2(gnoise(vec3((p + bend) * 1.7 + 11.9, u_phase)), gnoise(vec3((p + bend) * 1.7 + 67.3, u_phase)));
        p += 1.6 * u_warp * bend;
    }
    float n = layers(p + 100.0, u_phase, u_scale * px);
    float x = clamp((n - (1.0 - u_level)) * 1.6 * u_contrast + 0.5 * u_level, 0.0, 1.0);
    float light = x * x * (3.0 - 2.0 * x);
    light *= light;  // even steps to the eye, rather than to a light meter
    fragColor = vec4(vec3(light * u_intensity), clamp(light, 0.0, 1.0));
}
