#version 330 core
/*
hall.frag
A hall without end, in the dark. Sound goes out from the viewer and the stone shows only where a wave
front meets it: as points where it was surveyed, as contour lines where the drums are close.
The hall is what is left when two families of arched tunnels are cut out of solid stone, so its vaults,
piers and arches are exact and two short formulas are all there is to march.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform int u_samples;    // looks per pixel
uniform vec4 u_camera;    // x, height, z, roll
uniform vec4 u_look;      // turn to the side, turn up, zoom, twist of the hall per metre
uniform vec4 u_hall;      // half width of the tunnels, height where the arches start, half the bay, vault of the dome
uniform vec2 u_dome;      // centre z and radius of the great room, 0 for none
uniform vec4 u_body;      // height, z, radius and turn of the body that hangs there
uniform vec4 u_kicks0;    // seconds since the last kicks
uniform vec4 u_kicks1;
uniform vec4 u_chords;    // seconds since the last chords
uniform vec4 u_ink;       // light of the kicks, light of the chords, points 0 to lines 1, light of the body
uniform vec2 u_red;       // which of the last kicks is red, and how much
uniform vec4 u_tear;      // strength of the tearing, seed, light of what lingers, speed of the sound

const float TAU = 6.2831853;

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

vec3 untwist(vec3 p) {
    if (abs(u_look.w) > 1e-4) p.xy = rot((p.z - u_camera.z) * u_look.w) * (p.xy - vec2(0.0, 2.6)) + vec2(0.0, 2.6);
    return p;
}

// Air of a tunnel with a round arch: below 0 inside
float tunnel(float side, float y, float half_, float spring) {
    vec2 q = vec2(side, max(y - spring, 0.0));
    return length(q) - half_;
}

vec3 in_body(vec3 p) {
    p -= vec3(0.0, u_body.xy);
    p.xz = rot(u_body.w) * p.xz;
    p.xy = rot(0.62 + u_body.w * 0.37) * p.xy;
    return p;
}

float body(vec3 p) {
    vec3 a = abs(in_body(p));
    return (a.x + a.y + a.z - u_body.z) * 0.57735;
}

const float RIB = 0.56;    // from the edge of a bay to the side of its rib
const float DEEP = 0.13;   // how far a rib stands in
const float LEDGE = 0.10;  // the same for the ledge where the arches start

// A narrower tunnel at the edges of every bay
float ribs(float air, vec2 c) {
    float rim = u_hall.z - max(abs(c.x), abs(c.y));
    return min(air + DEEP, max(air, RIB - rim));
}

float ledge(float air, float y) { return max(air, min(0.14 - abs(y - u_hall.y), air + LEDGE)); }

// Distance to the stone. kind: 0 stone, 1 the body
float map(vec3 p, out float kind) {
    vec3 w = p;
    p = untwist(p);
    float bay = u_hall.z * 2.0;
    vec2 c = p.xz - bay * floor(p.xz / bay + 0.5);
    float a = tunnel(c.x, p.y, u_hall.x, u_hall.y), b = tunnel(c.y, p.y, u_hall.x, u_hall.y);
    float air = ledge(ribs(min(a, b), c), p.y);
    float solid = -air;
    if (u_dome.y > 0.1) {
        vec3 q = w - vec3(0.0, 0.0, u_dome.x);
        q.y *= u_dome.y / u_hall.w;
        solid = max(solid, (u_dome.y - length(q)) * 0.7);
    }
    float d = min(solid, p.y);
    kind = 0.0;
    if (u_body.z > 0.05) {
        float e = body(w);
        if (e < d) { d = e; kind = 1.0; }
    }
    return d;
}

vec3 normal(vec3 p, float t) {
    float k;
    vec2 e = vec2(1.0, -1.0) * (0.002 + 0.0006 * t);
    return normalize(e.xyy * map(p + e.xyy, k) + e.yyx * map(p + e.yyx, k)
                   + e.yxy * map(p + e.yxy, k) + e.xxx * map(p + e.xxx, k));
}

// Points of the survey on a surface, with sides of about cell metres. wide is the size of a pixel there
float points(vec2 s, float cell, float wide) {
    vec2 id = floor(s / cell), f = s / cell - id - 0.5;
    vec2 jitter = (vec2(hash(id), hash(id + 17.3)) - 0.5) * 0.55;
    float r = max(0.17, 0.75 * wide / cell);
    float dim = 0.17 / r;
    float dot_ = smoothstep(r, r * 0.35, length(f - jitter));
    return dot_ * dim * dim * (0.35 + 1.3 * hash(id + 5.5));
}

float lines(float x, float cell, float wide) {
    float f = abs(fract(x / cell) - 0.5) * cell;
    float w = max(0.012, wide * 0.75);
    return smoothstep(w, w * 0.25, f) * min(0.012 / w * 2.2, 1.0);
}

// A thin line where x is 0
float seam(float x, float wide) {
    float w = max(0.014, wide * 0.9);
    return smoothstep(w, w * 0.2, abs(x)) * min(0.014 / w * 2.0, 1.0);
}

// By place and not by normal: where the hall twists, the floor leans
bool on_floor(vec3 on, float wide) { return on.y < 0.01 + wide; }

// Lines along everything that turns or steps in the hall, and in y the way up along the stone
vec2 drawing(vec3 on, float wide) {
    float bay = u_hall.z * 2.0;
    vec2 c = on.xz - bay * floor(on.xz / bay + 0.5);
    float a = tunnel(c.x, on.y, u_hall.x, u_hall.y), b = tunnel(c.y, on.y, u_hall.x, u_hall.y);
    float side = a < b ? c.x : c.y;  // the tunnel this stone belongs to
    float up = on.y > u_hall.y ? u_hall.y + u_hall.x * atan(on.y - u_hall.y, max(abs(side), 1e-3)) : on.y;
    if (on_floor(on, wide)) return vec2(seam(ribs(min(a, b), c), wide), 0.0);
    float rim = u_hall.z - max(abs(c.x), abs(c.y));
    float wall = min(a, b), cut = ribs(wall, c), high = abs(on.y - u_hall.y) - 0.14;
    // Both corners of each step
    float edge = seam(a - b, wide) + seam(on.y, wide)
               + seam(length(vec2(rim - RIB, abs(wall + 0.5 * DEEP) - 0.5 * DEEP)), wide)
               + seam(length(vec2(high, abs(cut + 0.5 * LEDGE) - 0.5 * LEDGE)), wide);
    return vec2(min(edge, 1.0), up);
}

vec3 shade_at(vec2 uv) {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (uv * 2.0 - 1.0) * vec2(aspect, 1.0);

    // High drums tear the picture sideways in bands
    float band = floor(p.y * 17.0 + u_tear.y * 3.0);
    float torn = step(0.80, hash(vec2(band, u_tear.y))) * u_tear.x;
    float shift = (hash(vec2(band, u_tear.y + 9.0)) - 0.5) * torn;
    p.x += shift * 0.5;

    vec2 q = rot(u_camera.w) * p;
    vec3 ro = u_camera.xyz, rd = normalize(vec3(q, u_look.z));
    rd.yz = rot(-u_look.y) * rd.yz;
    rd.xz = rot(-u_look.x) * rd.xz;

    float t = 0.05, kind = 0.0, d = 0.0;
    float reach = 70.0;
    float careful = 1.0 / (1.0 + abs(u_look.w) * 5.0);
    for (int i = 0; i < 110; i++) {
        d = map(ro + rd * t, kind);
        if (d < 0.0008 * t || t > reach) break;
        t += d * careful;
    }
    vec3 col = vec3(0.0);
    if (t < reach) {
        vec3 at = ro + rd * t;
        vec3 n = normal(at, t);
        vec3 on = untwist(at);
        vec3 m = kind > 0.5 ? n : normalize(untwist(at + n * 0.01) - on);
        float face = max(dot(-rd, n), 0.0);
        float wide = 2.0 / (u_resolution.y * u_look.z) * t / max(sqrt(face), 0.25);

        // Lay the survey flat on whichever way the stone faces
        vec3 a = abs(m);
        vec2 s = a.y > max(a.x, a.z) ? on.xz : a.x > a.z ? on.zy : on.xy;
        // Points thin out with distance, two sizes blended, so that they never crowd into grey
        float want = log2(max(wide * 5.5, 0.045) / 0.045);
        float low = floor(want), part = want - low;
        float cell = 0.045 * exp2(low);
        float dots = mix(points(s, cell, wide), points(s + 7.7, cell * 2.0, wide), part);
        float contour, edge;
        if (kind > 0.5) {
            vec3 o = in_body(at), b = abs(o) / u_body.z;
            contour = lines(o.y, 0.055 * u_body.z, wide);
            edge = seam(min(b.x, min(b.y, b.z)) * u_body.z, wide * 1.6);
        } else {
            vec2 drawn = drawing(on, wide);
            edge = drawn.x * smoothstep(60.0, 20.0, t);
            if (u_dome.y > 0.1 && length(at - vec3(0.0, 0.0, u_dome.x)) < u_dome.y * 0.97) edge = 0.0;
            contour = on_floor(on, wide) ? lines(on.z, 0.5, wide * 1.5) : lines(drawn.y, 0.125, wide);
        }
        contour *= smoothstep(0.125, 0.04, wide);

        float ink = mix(dots * 1.5, dots * 0.55 + contour * 0.9, u_ink.z);
        float speed = u_tear.w;
        float light = 0.0, red = 0.0, front = 0.0;
        for (int i = 0; i < 8; i++) {
            float age = i < 4 ? u_kicks0[i] : u_kicks1[i - 4];
            if (age > 8.0) continue;
            float x = age * speed - t;      // how far the wave is past this place
            if (x < -0.2) continue;
            float fade = exp(-age * 0.42);
            float f = exp(-x * x / 0.09) + 0.35 * exp(-abs(x) * 1.6);
            front += f * fade;
            light += (f + u_tear.z * exp(-max(x, 0.0) * 0.16)) * fade * u_ink.x;
            if (i == int(u_red.x)) red += u_red.y * (f * 1.6 + 0.10 * exp(-max(x, 0.0) * 0.25)) * fade;
        }
        for (int i = 0; i < 4; i++) {
            float age = u_chords[i];
            if (age > 8.0) continue;
            float x = age * speed * 0.55 - t;
            if (x < -0.4) continue;
            float f = 0.55 * exp(-x * x / 0.5) + 0.30 * exp(-max(x, 0.0) * 0.22);
            light += f * exp(-age * 0.50) * u_ink.y;
        }
        float shade = 0.30 + 0.70 * face;
        float air = exp(-t * 0.020);
        vec3 pale = mix(vec3(0.55, 0.72, 0.86), vec3(1.0, 0.98, 0.94), clamp(front, 0.0, 1.0));
        col = pale * (ink + edge * 0.8) * light * shade * air * 1.6;
        col += pale * front * front * 0.05 * u_ink.x * air * shade;
        vec3 blood = vec3(1.0, 0.035, 0.02);
        col = mix(col, blood * (ink * 1.6 + edge + 0.10) * red * air * 2.2, clamp(red * 1.4, 0.0, 1.0));
        if (kind > 0.5) col += blood * (contour * 0.55 + edge * 2.2 + 0.02) * (0.35 + 0.9 * exp(-u_chords.x * 2.0)) * u_ink.w;
    }
    col *= 1.0 + torn * 0.8;
    return max(col, 0.0);
}

void main() {
    // Several looks per pixel, on a turned grid, for edges as smooth as film
    vec3 sum = vec3(0.0);
    for (int i = 0; i < u_samples; i++) {
        vec2 jitter = u_samples == 1 ? vec2(0.0) : vec2(fract(0.5 + 0.7549 * float(i)), (float(i) + 0.5) / float(u_samples)) - 0.5;
        sum += min(shade_at(v_uv + jitter / u_resolution), 16.0);
    }
    fragColor = vec4(sum / float(u_samples), 1.0);
}
