#version 330 core
/*
umbra-flow.frag
Dye simulation. The previous frame is pulled backwards along a curl-noise
velocity field, faded, and new dye is emitted by the active scenes.
Channels: r = white-hot (short-lived), g = accent (medium), b = deep (long-lived).
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_previous;
uniform vec2 u_resolution;
uniform float u_dt;
uniform float u_clock;
uniform bool u_reset;
uniform vec3 u_scene;
uniform float u_flow;
uniform float u_trail;
uniform float u_intensity;
uniform float u_kick;
uniform float u_mid;
uniform float u_hat;
uniform float u_ring;
uniform float u_shot;
uniform float u_seed;
uniform float u_spectrum[64];

const float TAU = 6.2831853;

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
               mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

float potential(vec2 p) {
    float c = u_clock;
    return noise(p * 1.5 + vec2(c * 0.11, -c * 0.07)) * 0.60
         + noise(p * 3.7 + vec2(-c * 0.16, c * 0.13) + 17.0) * 0.20
         + noise(p * 9.0 + vec2(c * 0.21, c * 0.19) + 41.0) * 0.045;
}

// Divergence-free, so the dye folds into sheets instead of clumping
vec2 curl(vec2 p) {
    const float e = 0.004;
    float n = potential(p + vec2(0, e)), s = potential(p - vec2(0, e));
    float r = potential(p + vec2(e, 0)), l = potential(p - vec2(e, 0));
    return vec2(n - s, l - r) / (2.0 * e);
}

// Catmull-Rom: keeps filaments sharp over hundreds of resamples
vec3 samplePrevious(vec2 uv) {
    vec2 pos = uv * u_resolution, c = floor(pos - 0.5) + 0.5, f = pos - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 p0 = (c - 1.0) / u_resolution, p3 = (c + 2.0) / u_resolution;
    vec2 p12 = (c + w2 / w12) / u_resolution;
    vec3 s = texture(u_previous, vec2(p12.x, p0.y)).rgb * w12.x * w0.y
           + texture(u_previous, vec2(p0.x, p12.y)).rgb * w0.x * w12.y
           + texture(u_previous, vec2(p12.x, p12.y)).rgb * w12.x * w12.y
           + texture(u_previous, vec2(p3.x, p12.y)).rgb * w3.x * w12.y
           + texture(u_previous, vec2(p12.x, p3.y)).rgb * w12.x * w3.y;
    float total = w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y;
    return max(s / total, 0.0);
}

float band(float x) {
    float i = clamp(x, 0.0, 1.0) * 63.0;
    int a = int(i);
    return mix(u_spectrum[a], u_spectrum[min(a + 1, 63)], fract(i));
}

// Distance to a line that moved by `travel` during the frame. Smearing the emitter over
// its own travel leaves a continuous sheet instead of one rung per frame.
float swept(float d, float travel) {
    return d - clamp(d, min(travel, 0.0), max(travel, 0.0));
}

float line(float d, float w) {
    return exp(-d * d / (w * w));
}

void main() {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (v_uv * 2.0 - 1.0) * vec2(aspect, 1.0);
    // Close shot: the eclipse sinks and swells until its limb becomes a horizon
    vec2 pc = p + vec2(0.0, 1.22 * u_shot);
    float r = length(pc);
    vec2 dir = pc / max(r, 1e-4);
    float px = 2.0 / min(u_resolution.y, 900.0);  // one line weight at any output size

    // --- Velocity ---
    vec2 vel = curl(p) * (0.13 + 0.10 * u_mid) * (1.0 - 0.45 * u_scene.z);
    float outside = smoothstep(u_ring * 0.8, u_ring * 1.1, r);
    vel += u_scene.x * dir * outside * (0.10 + 0.95 * u_kick * exp(-2.2 * abs(r - u_ring)));
    vel += u_scene.x * vec2(-dir.y, dir.x) * 0.07 * outside;
    vel += u_scene.y * vec2(0.05, 0.10 + 0.10 * u_mid);
    // Lattice: one vortex, which splits into a counter-rotating pair in the close shot
    vec2 a1 = p - vec2(0.85 * u_shot, 0.0), a2 = p + vec2(0.85 * u_shot, 0.0);
    vec2 swirl = vec2(-a1.y, a1.x) / max(length(a1), 0.05) * exp(-length(a1) * 0.8)
               + vec2(-a2.y, a2.x) / max(length(a2), 0.05) * exp(-length(a2) * 0.8) * (1.0 - 2.0 * u_shot);
    vel += u_scene.z * (swirl * (0.09 + 0.31 * u_kick) - p * 0.05);
    vel *= u_flow;

    vec3 dye = vec3(0.0);
    if (!u_reset) {
        vec2 from = v_uv - vel * u_dt / (2.0 * vec2(aspect, 1.0));
        dye = samplePrevious(from);
        // Nothing flows in from outside the frame, otherwise edge pixels smear inwards
        vec2 margin = min(from, 1.0 - from) * u_resolution;
        dye *= smoothstep(0.0, 6.0, min(margin.x, margin.y));
        dye *= exp(-u_dt * vec3(4.5, 1.5, 0.55) / max(u_trail, 0.05));
    }

    // --- Emitters ---
    float emit = 0.0;

    if (u_scene.x > 0.003) {
        // Corona: a ring whose edge is the spectrum, mirrored left to right
        float a = min(abs(atan(pc.x, pc.y)) / (TAU * 0.5) * (1.0 + 2.4 * u_shot), 1.0);
        float level = band(a);
        float wobble = noise(dir * 3.0 + u_clock * 0.3) - 0.5;
        float edge = u_ring + 0.02 * wobble + 0.13 * level * level;
        float fibre = pow(noise(dir * 68.0 * u_ring + vec2(u_clock * 0.9, u_seed * 3.1)), 5.0) * 4.0;
        float shell = line(swept(r - edge, dot(vel, dir) * u_dt), px * 2.0) + 0.12 * line(r - edge, px * 16.0);
        emit += u_scene.x * shell * (0.10 + fibre * (0.35 + 1.2 * level + 3.2 * u_kick));
    }

    if (u_scene.y > 0.003) {
        // Strata: long threads, one per band, swelling with their own part of the spectrum
        float rows = 11.0;
        float y = (p.y + 0.95) / 1.7 * rows;
        for (float k = 0.0; k < rows; k += 1.0) {
            float level = band((k + 0.5) / rows);
            float wave = (noise(vec2(p.x * 1.3 + k * 9.0, u_clock * 0.25 + k)) - 0.5) * (0.8 + 1.5 * level);
            float gate = 1.3 * pow(noise(vec2(p.x * 2.1 - u_clock * 0.5, k * 7.3)), 3.0);
            float fine = 0.4 + noise(vec2(p.x * 60.0, k * 3.0 + u_clock));
            emit += u_scene.y * line(swept((y - k - wave) * 1.7 / rows, vel.y * u_dt), px * 1.5) * gate * fine
                  * (0.35 + 3.0 * level * level);
        }
    }

    if (u_scene.z > 0.003) {
        // Lattice: a grid of sparks. Hats pick cells at random, kicks fire a ring of them
        float cell = 0.17;
        vec2 g = p / cell, id = floor(g) + 0.5, q = (g - id) * cell;
        vec2 path = vel * u_dt;
        q -= path * clamp(dot(q, path) / max(dot(path, path), 1e-9), 0.0, 1.0);
        float pick = hash(id + floor(u_clock * 7.0) * 1.7);
        float level = band(clamp(length(id) * cell / 1.9, 0.0, 1.0));
        float wave = line(length(id) * cell - (1.0 - u_kick) * 2.0, 0.16) * step(0.05, u_kick);
        float dot_ = line(length(q), px * (1.6 + 1.6 * level));
        emit += u_scene.z * dot_ * (0.10 + 1.5 * level * level
              + 6.0 * u_hat * step(0.82, pick) + 9.0 * wave);
    }

    emit *= u_intensity * u_dt * 60.0;
    dye += emit * vec3(0.13, 0.22, 0.12);
    fragColor = vec4(min(dye, 12.0), 1.0);
}
