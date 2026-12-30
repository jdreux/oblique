#version 330 core
/*
body.frag
The body: a sphere whose skin is raised where the pattern of grow.frag has grown, lit from the side.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_skin;
uniform vec2 u_resolution;
uniform int u_samples;    // looks per pixel
uniform float u_time;
uniform vec4 u_view;      // centre of the body on screen, its radius (frame half heights), roll
uniform vec4 u_turn;      // turn about the upright and the level axis, height of the skin, light of the key
uniform vec3 u_key;       // direction of the key light
uniform vec4 u_waves;     // seconds since the last kicks
uniform vec4 u_from;      // where on the body the waves start, and their strength
uniform vec4 u_glow;      // light of young tissue, of the furrows, of the rim, and the breath

const float MAP = 1.4142136;

vec2 to_map(vec3 n) {
    // Equal areas: the point facing us is the middle of the map
    float r = sqrt(max(1.0 - n.z, 0.0));
    vec2 dir = n.xy / max(length(n.xy), 1e-5);
    return 0.5 + 0.49 * dir * r / MAP;
}

vec4 cubic(vec2 uv) {
    vec2 size = vec2(textureSize(u_skin, 0));
    vec2 p = uv * size - 0.5, i = floor(p), f = p - i;
    vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w3 = f * f * f / 6.0;
    vec2 w1 = 2.0 / 3.0 - 0.5 * f * f * (2.0 - f), w2 = 1.0 - w0 - w1 - w3;
    vec2 g0 = w0 + w1, g1 = w2 + w3;
    vec2 a = (i - 0.5 + w1 / g0) / size, b = (i + 1.5 + w3 / g1) / size;
    return (texture(u_skin, a) * g0.x + texture(u_skin, vec2(b.x, a.y)) * g1.x) * g0.y
         + (texture(u_skin, vec2(a.x, b.y)) * g0.x + texture(u_skin, b) * g1.x) * g1.y;
}

float relief(float v) { return smoothstep(0.04, 0.36, v); }

mat3 turn;

float height(vec3 p) { return relief(texture(u_skin, to_map(turn * normalize(p))).g); }
float height_fine(vec3 p) { return relief(cubic(to_map(turn * normalize(p))).g); }

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

vec3 shade_at(vec2 uv) {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (uv * 2.0 - 1.0) * vec2(aspect, 1.0);
    vec2 q = (p - u_view.xy) / u_view.z;
    float cr = cos(u_view.w), sr = sin(u_view.w);
    float cy = cos(u_turn.x), sy = sin(u_turn.x), cx = cos(u_turn.y), sx = sin(u_turn.y);
    turn = mat3(cr, sr, 0, -sr, cr, 0, 0, 0, 1) * mat3(1, 0, 0, 0, cx, sx, 0, -sx, cx) * mat3(cy, 0, -sy, 0, 1, 0, sy, 0, cy);

    float lift = u_turn.z, outer = 1.0 + lift;
    vec3 col = vec3(0.0);
    float rr = dot(q, q);
    float edge = sqrt(rr);

    if (rr < outer * outer) {
        // Straight in from the front until the skin is met
        float z = sqrt(outer * outer - rr);
        float floor_ = rr < 1.0 ? sqrt(1.0 - rr) : -0.35;
        float dz = (z - floor_) / 26.0;
        vec3 at = vec3(q, z);
        bool hit = false;
        for (int i = 0; i < 27; i++) {
            if (length(at) < 1.0 + lift * height(at)) { hit = true; break; }
            at.z -= dz;
        }
        if (hit) {
            float a = 0.0, b = dz;
            for (int i = 0; i < 4; i++) {
                float m = 0.5 * (a + b);
                vec3 c = vec3(q, at.z + m);
                if (length(c) < 1.0 + lift * height_fine(c)) a = m; else b = m;
            }
            at.z += a;
        }
        if (hit || rr < 1.0) {
            vec3 n0 = normalize(at);
            vec3 tx = normalize(cross(vec3(0, 1, 0.01), n0)), ty = cross(n0, tx);
            float e = 0.0045;
            float h = height_fine(n0);
            float hx = height_fine(n0 + tx * e) - height_fine(n0 - tx * e);
            float hy = height_fine(n0 + ty * e) - height_fine(n0 - ty * e);
            vec3 n = normalize(n0 - (tx * hx + ty * hy) * lift / (2.0 * e));

            // How much of the surroundings stands above this point
            float shut = 0.0;
            for (int i = 0; i < 8; i++) {
                float w = 6.2831853 * (float(i) + 0.5) / 8.0;
                vec3 d = cos(w) * tx + sin(w) * ty;
                shut += max(height(n0 + d * 0.035) - h, 0.0) + 0.6 * max(height(n0 + d * 0.075) - h, 0.0);
            }
            float open = exp(-shut * 0.36);
            // The shadow of the skin on itself
            float shade = 1.0;
            vec3 key = normalize(u_key);
            for (int i = 1; i <= 7; i++) {
                vec3 s = at + key * (0.018 * float(i));
                shade = min(shade, 1.0 - clamp((1.0 + lift * height(s) - length(s)) * 45.0, 0.0, 1.0));
            }
            vec4 skin = cubic(to_map(turn * n0));

            vec3 view = vec3(0, 0, 1);
            float lit = max(dot(n, key), 0.0) * smoothstep(-0.12, 0.25, dot(n0, key)) * shade;
            vec3 half_ = normalize(key + view);
            float gloss = pow(max(dot(n, half_), 0.0), 70.0) * shade * smoothstep(0.0, 0.2, dot(n0, key));
            float rim = pow(1.0 - max(dot(n, view), 0.0), 3.0);
            float behind = max(dot(n, normalize(vec3(0.75, 0.35, -0.75))), 0.0);

            vec3 bone = mix(vec3(0.030, 0.034, 0.038), vec3(0.74, 0.71, 0.65), h);
            col = bone * lit * u_turn.w * open;
            col += vec3(1.0, 0.97, 0.90) * gloss * 0.6 * u_turn.w * (0.25 + 0.75 * h);
            col += vec3(0.50, 0.66, 0.72) * behind * rim * 1.6 * u_glow.z * (0.35 + 0.65 * open);
            col += bone * vec3(0.5, 0.62, 0.70) * 0.012 * open;

            // Each kick starts a wave that runs over the body and lights the living tissue it passes
            float far = acos(clamp(dot(turn * n0, normalize(u_from.xyz)), -1.0, 1.0));
            float passing = 0.0;
            for (int i = 0; i < 4; i++) {
                float x = far - u_waves[i] * 2.3;
                passing += exp(-abs(x) * (x > 0.0 ? 26.0 : 5.0)) * exp(-u_waves[i] * 0.9);
            }
            vec3 cold = vec3(0.03, 0.85, 0.62), pale = vec3(0.45, 1.0, 0.85);
            float flank = 4.0 * h * (1.0 - h);
            col += mix(cold, pale, passing) * passing * u_from.w * (0.12 + 0.9 * flank + 0.5 * h) * (0.4 + 0.6 * open);
            col += cold * skin.b * u_glow.x * (0.25 + 0.75 * flank);
            // Light from inside, where the skin is thin
            col += cold * (1.0 - h) * open * u_glow.y * (0.25 + 0.75 * n0.z);
        }
        col *= smoothstep(outer, outer - 0.004, edge);
    }
    // Air around the body, and dust in it
    float air = exp(-max(edge - 1.0, 0.0) * 3.2) * step(1.0, edge);
    vec2 side = normalize(q + 1e-4);
    col += vec3(0.03, 0.10, 0.09) * air * 0.10 * (u_glow.y * 2.0 + u_from.w * 0.25 * exp(-u_waves.x * 3.0));
    for (int k = 0; k < 2; k++) {
        float cells = k == 0 ? 7.0 : 13.0;
        vec2 g = p * cells + vec2(u_time * (0.10 + 0.07 * float(k)), -u_time * 0.13) + float(k) * 31.0;
        vec2 id = floor(g), f = fract(g) - 0.5;
        float pick = hash(id);
        vec2 at = (vec2(hash(id + 3.1), hash(id + 7.7)) - 0.5) * 0.7;
        float size = 0.030 + 0.05 * hash(id + 1.7);
        float mote = smoothstep(size, 0.0, length(f - at)) * step(0.80, pick);
        float seen = k == 0 ? 1.0 : smoothstep(0.98, 1.06, edge);
        col += vec3(0.55, 0.75, 0.72) * mote * 0.09 * seen * (0.3 + 0.7 * max(dot(side, normalize(u_key.xy)), 0.0)) * u_turn.w;
    }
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
