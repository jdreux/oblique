#version 330 core
/*
halo.frag
Rings of light over black water. Nothing is marched: a pixel meets the sky or the plane of the water,
and there its ray is bent by the slope of the waves and sent back up. A ring is a true circle seen from
far away, so its picture is an ellipse, down to a single line when it stands edge on.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform float u_time;
uniform vec4 u_camera;    // x, height, z, pitch
uniform float u_zoom;
uniform vec4 u_ring0;     // radius, and the unit normal it faces along
uniform vec4 u_ring1;
uniform vec4 u_ring2;
uniform vec3 u_gain;      // light of each ring
uniform float u_height;   // of the centre of the rings above the water
uniform float u_warmth;   // 0 moonlight, 1 ember
uniform float u_flare;    // length of the filaments on the rings
uniform vec4 u_arc;       // angle of the lit arc, its strength, strength of the mist, swell of the water
uniform vec4 u_kicks0;    // seconds since the last kicks
uniform vec4 u_kicks1;
uniform vec2 u_figure;    // where someone stands on the water, and how tall

const float FAR = 26.0;   // z of the rings
const float TAU = 6.2831853;

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

// Value noise and its slope
vec3 noised(vec2 p) {
    vec2 i = floor(p), f = p - i;
    vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
    float a = hash(i), b = hash(i + vec2(1, 0)), c = hash(i + vec2(0, 1)), d = hash(i + vec2(1, 1));
    float k = a - b - c + d;
    return vec3(a + (b - a) * u.x + (c - a) * u.y + k * u.x * u.y,
                du * (vec2(b - a, c - a) + k * u.yx));
}

float noise(vec2 p) { return noised(p).x; }

// Distance to an ellipse with half axes r.x >= r.y; r.y may be 0
float ellipse(vec2 p, vec2 r) {
    p = abs(p);
    if (r.y < 0.012 * r.x) return length(vec2(max(p.x - r.x, 0.0), p.y));  // as good as a line
    // Three turns towards the nearest point, along the evolute
    vec2 t = vec2(0.70710678);
    for (int i = 0; i < 4; i++) {
        vec2 e = vec2(r.x * r.x - r.y * r.y, r.y * r.y - r.x * r.x) * t * t * t / r;
        vec2 a = r * t - e, b = p - e;
        t = clamp((b * (length(a) / max(length(b), 1e-6)) + e) / r, 0.0, 1.0);
        t /= max(length(t), 1e-6);
    }
    return length(p - r * t);
}

vec3 heat(float x) {
    vec3 ember = vec3(1.0, 0.27, 0.045) * x + vec3(0.75, 0.55, 0.24) * x * x * 0.55;
    vec3 moon = vec3(0.20, 0.42, 1.0) * x * 0.75 + vec3(0.6, 0.75, 0.8) * x * x * 0.6;
    return mix(moon, ember, u_warmth);
}

// Light of one ring at q, measured from the centre of the rings. blur widens it, keeping its light
float ring(vec2 q, vec4 ring, float blur, bool fine) {
    vec2 across = length(ring.yz) > 1e-4 ? normalize(ring.yz) : vec2(1, 0);
    vec2 p = vec2(dot(q, vec2(-across.y, across.x)), dot(q, across));
    float d = ellipse(p, ring.x * vec2(1.0, abs(ring.w)));
    float angle = atan(q.y, q.x);
    float wave = 0.5 + 0.5 * cos(angle - u_arc.x);
    float arc = 0.55 + u_arc.y * wave * wave * wave * wave * 1.8;

    float w = 0.045 + blur;
    float core = 0.05 / w * exp(-d * d / (w * w));
    float near = 0.05 * exp(-d * 2.6) + 0.012 / (0.35 + d * d);
    float light = core * 3.0 + near;
    if (fine && u_flare > 0.01) {
        // Filaments: noise drawn out along the radius, streaming away from the ring
        float r = length(q), out_ = r - ring.x;
        vec2 dir = q / max(r, 1e-3);
        float bend = 0.5 * noise(dir * 3.0 + vec2(r * 0.8 - u_time * 0.4, 7.0));
        float ca = cos(bend), sa = sin(bend);
        dir = mat2(ca, sa, -sa, ca) * dir;
        float n = noise(dir * 22.0 + vec2(0.0, out_ * 0.7 - u_time * 1.1)) * 0.6
                + noise(dir * 55.0 + vec2(out_ * 1.3 - u_time * 1.7, 3.0)) * 0.4;
        float reach = u_flare * (0.35 + 1.3 * noise(dir * 2.4 + u_time * 0.21));
        light += pow(n, 3.0) * 1.7 * exp(-d / max(reach, 0.02)) * step(0.0, out_) * smoothstep(0.0, 0.35, abs(ring.w));
        light += pow(n, 3.0) * 0.7 * exp(-d / max(reach * 0.3, 0.02)) * step(out_, 0.0) * smoothstep(0.0, 0.35, abs(ring.w));
    }
    return light * arc;
}

vec3 rings(vec2 q, float blur, bool fine) {
    vec3 c = vec3(0.0);
    if (u_gain.x > 0.002) c += heat(ring(q, u_ring0, blur, fine)) * u_gain.x;
    if (u_gain.y > 0.002) c += heat(ring(q, u_ring1, blur, false)) * u_gain.y;
    if (u_gain.z > 0.002) c += heat(ring(q, u_ring2, blur, false)) * u_gain.z;
    return c;
}

// A standing person of height 1, feet at the origin
float figure(vec2 p) {
    float head = length(p - vec2(0.0, 0.925)) - 0.068;
    float y = clamp(p.y, 0.0, 0.80);
    float wide = mix(0.055, 0.125, smoothstep(0.05, 0.74, y)) - 0.075 * smoothstep(0.74, 0.86, p.y);
    float coat = max(abs(p.x) - wide, p.y - 0.85);
    return min(head, coat);
}

// What a ray sees above the water
vec3 sky(vec3 ro, vec3 rd, float blur, bool fine) {
    float ahead = max(rd.z, 0.05);
    vec3 at = ro + rd * ((FAR - ro.z) / ahead);
    // Someone stands before the rings and is only ever seen as a shape
    vec3 s = ro + rd * ((FAR - 3.0 - ro.z) / ahead);
    float d = figure((s.xy - vec2(u_figure.x, 0.0)) / u_figure.y) * u_figure.y;
    float soft = 0.006 + blur * 0.5;
    float body = smoothstep(soft, -soft, d);

    vec2 q = at.xy - vec2(0.0, u_height);
    vec3 light = rings(q, blur, fine);
    // Mist lies on the water and shows where the light is
    float bank = noise(vec2(at.x * 0.10 + u_time * 0.05, at.y * 0.5 - u_time * 0.03)) * 0.65
               + noise(vec2(at.x * 0.31 - u_time * 0.08, at.y * 1.3)) * 0.35;
    float glow = dot(u_gain, vec3(0.5)) / (1.0 + 0.035 * dot(q, q));
    light += heat(0.30) * u_arc.z * glow * bank * bank * exp(-max(at.y, 0.0) * 0.42);
    // The sky that the water mirrors is a little brighter than the one the camera sees, so that every wave shows
    if (!fine) light += heat(0.085) * glow * exp(-0.10 * at.y) / (1.0 + 0.012 * at.x * at.x);
    return light * (1.0 - body);
}

// Slope of the water at p. span is the size of the pixel there; what is finer goes into rough
vec2 slope(vec2 p, vec2 span, out float rough) {
    vec2 s = vec2(0.0);
    rough = 0.0;
    float f = 0.32, a = 0.055 * u_arc.w;
    mat2 turn = mat2(0.80, 0.60, -0.60, 0.80);
    vec2 q = p, drift = vec2(0.24, 0.52);
    mat2 back = mat2(1.0);
    for (int i = 0; i < 6; i++) {
        vec3 n = noised(q * f + drift * u_time * (0.6 + 0.22 * float(i)) + float(i) * 13.7);
        float keep = 1.0 - smoothstep(0.25, 1.1, max(span.x, span.y * 0.35) * f);
        s += back * n.yz * a * keep;
        rough += a * a * (1.0 - keep);
        q = turn * q;
        back = back * transpose(turn);
        f *= 1.93;
        a *= 0.80;
    }
    // Each kick drops into the water under the rings and spreads
    vec2 from = p - vec2(0.0, FAR - 3.0);
    float r = length(from);
    for (int i = 0; i < 8; i++) {
        float age = i < 4 ? u_kicks0[i] : u_kicks1[i - 4];
        if (age > 6.0) continue;
        float x = r - age * 5.5 - 0.3;
        float w = 0.34 + 0.10 * age;
        float packet = exp(-x * x / (w * w)) * exp(-age * 0.55) * (1.0 - exp(-age * 9.0));
        float keep = 1.0 - smoothstep(0.5, 2.0, span.y * 0.35);
        s += from / max(r, 0.1) * sin(x * 5.0) * packet * 0.26 * keep;
    }
    return s;
}

void main() {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (v_uv * 2.0 - 1.0) * vec2(aspect, 1.0);
    vec3 ro = vec3(u_camera.x, u_camera.y, u_camera.z);
    // The camera turns to keep the rings where the patch wants them: x of the frame is shifted, not swung
    vec3 rd = normalize(vec3(p, u_zoom));
    float c = cos(u_camera.w), s = sin(u_camera.w);
    rd.yz = mat2(c, -s, s, c) * rd.yz;

    vec3 col;
    float pixel = 2.0 / (u_resolution.y * u_zoom);
    if (rd.y > -0.0004) {
        col = sky(ro, rd, 0.0, true);
    } else {
        float t = min(-ro.y / rd.y, 400.0);
        vec2 at = ro.xz + rd.xz * t;
        vec2 span = vec2(pixel * t, pixel * t * t / ro.y);
        float rough;
        vec2 g = slope(at, span, rough);
        g *= 1.0 / (1.0 + t * 0.012);
        vec3 n = normalize(vec3(-g.x, 1.0, -g.y));
        vec3 up = reflect(rd, n);
        up.y = abs(up.y) + 1e-4;
        float away = max(FAR - at.y, 0.5);
        // Far water is rougher than a pixel can show: spread the light instead of letting it flicker
        float blur = min(sqrt(rough) * away * 0.55 + 0.004 * away * 0.5, 1.6);
        float facing = max(dot(-rd, n), 0.0);
        float mirror = 0.05 + 0.95 * pow(1.0 - facing, 4.0);
        col = sky(vec3(at.x, 0.0, at.y), up, blur, false) * mirror;
        // The horizon melts into the mist
        col = mix(sky(ro, normalize(vec3(rd.x, 0.0004, rd.z)), 0.3, false), col, exp(-max(t - 30.0, 0.0) * 0.012));
    }
    fragColor = vec4(max(col, 0.0), 1.0);
}
