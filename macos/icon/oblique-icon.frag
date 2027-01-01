#version 300 es
precision highp float;
out vec4 fragColor;
uniform float u_size;   // pixels across the icon
const float PI = 3.14159265;
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
// One slanted line, and light falling away from it as points: each is on or off, and fewer are on further out.
const float FALL = 4.60;
vec3 art(vec2 p) {
    vec2 q = rot(radians(58.)) * p;
    float w = max(.012, 2.2 / u_size);
    if (true && abs(q.y) < w) return vec3(1.);
    if (q.y > 0.) return vec3(0.);
    float light = exp(q.y * FALL) * exp(-q.x * q.x * .35);
    // a point is a whole number of pixels at every size; small sizes keep some of the smooth light under it
    float px = u_size > 200. ? max(1., floor(5. * u_size / 1024. + .5)) : u_size > 100. ? 1. : u_size > 50. ? 1. : 1.;
    float mixed = u_size > 200. ? 1. : u_size > 100. ? 0.9 : u_size > 50. ? 0.7 : 0.3;
    float on = hash(floor((p * 412. / 1024. + .5) * u_size / px) + 400.) < light ? 1. : 0.;
    return vec3(mix(pow(light, 1.6) * .8, on, mixed));
}
void main() {
    vec3 sum = vec3(0.); float cover = 0.;
    const int N = 6;
    for (int i = 0; i < N * N; i++) {
        vec2 o = (vec2(i % N, i / N) + .5) / float(N);
        vec2 p = ((floor(gl_FragCoord.xy) + o) / u_size - .5) * 1024. / 412.;   // the tile spans -1 to 1
        vec2 q = abs(p) - (1. - .45);
        float tile = length(max(q, 0.)) + min(max(q.x, q.y), 0.) - .45;
        if (tile < 0.) { sum += clamp(art(p), 0., 1.); cover += 1.; }
    }
    float a = cover / float(N * N);
    // light is added up linearly, then encoded for the screen, with a grain of dither against banding
    vec3 c = pow(sum / max(cover, 1.), vec3(1. / 2.2)) + (hash(gl_FragCoord.xy) - .5) / 255.;
    fragColor = vec4(c * a, a);
}
