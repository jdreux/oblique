#version 330 core
/*
umbra.frag
Lights and colours the dye, then draws the eclipse body and the hairline layer.
Output is linear HDR and expects a tone-mapping pass (see BloomGradeModule).
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_flow_tex;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_scene;
uniform vec3 u_palette;
uniform float u_kick;
uniform float u_bass;
uniform float u_hat;
uniform float u_energy;
uniform float u_ring;
uniform float u_shot;
uniform float u_spectrum[64];

const float PI = 3.14159265;

struct Palette { vec3 hot; vec3 accent; vec3 deep; };

Palette palette(vec3 w) {
    Palette ember = Palette(vec3(1.0, 0.62, 0.34), vec3(1.0, 0.105, 0.006), vec3(0.17, 0.008, 0.035));
    Palette violet = Palette(vec3(0.86, 0.95, 1.0), vec3(0.13, 0.20, 1.0), vec3(0.02, 0.07, 0.20));
    Palette bone = Palette(vec3(1.0, 0.97, 0.92), vec3(0.42, 0.42, 0.44), vec3(0.30, 0.006, 0.012));
    w /= max(w.x + w.y + w.z, 1e-3);
    return Palette(ember.hot * w.x + violet.hot * w.y + bone.hot * w.z,
                   ember.accent * w.x + violet.accent * w.y + bone.accent * w.z,
                   ember.deep * w.x + violet.deep * w.y + bone.deep * w.z);
}

float density(vec2 uv) {
    vec3 d = texture(u_flow_tex, uv).rgb;
    return log(1.0 + d.r + d.g + d.b);
}

void main() {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (v_uv * 2.0 - 1.0) * vec2(aspect, 1.0);
    vec2 pc = p + vec2(0.0, 1.22 * u_shot);
    float r = length(pc);
    float px = 2.0 / u_resolution.y;
    Palette pal = palette(u_palette);

    vec3 dye = texture(u_flow_tex, v_uv).rgb;
    vec3 col = pal.hot * dye.r + pal.accent * dye.g + pal.deep * dye.b;

    // Treat density as a height field and light it, which turns smoke into silk
    vec2 e = 1.5 / vec2(textureSize(u_flow_tex, 0));
    float dx = density(v_uv + vec2(e.x, 0)) - density(v_uv - vec2(e.x, 0));
    float dy = density(v_uv + vec2(0, e.y)) - density(v_uv - vec2(0, e.y));
    vec3 n = normalize(vec3(-dx, -dy, 0.10));
    vec3 light = normalize(vec3(-0.5, 0.75, 0.55));
    float diffuse = max(dot(n, light), 0.0) / light.z;
    float spec = pow(max(dot(reflect(-light, n), vec3(0, 0, 1)), 0.0), 18.0);
    float body = density(v_uv);
    col *= mix(1.0, diffuse, 0.55);
    col += spec * body * mix(pal.accent, pal.hot, 0.35) * 0.35;

    // Eclipse: an occluding sphere with a thin lit limb
    float sphere = u_ring * 0.985;
    float disc = smoothstep(px, -px, r - sphere) * u_scene.x;
    float z = sqrt(max(1.0 - r * r / (sphere * sphere), 0.0));
    float limb = pow(1.0 - z, 5.0) * (0.35 + 0.65 * max(dot(pc / max(r, 1e-4), light.xy), 0.0));
    vec3 globe = pal.accent * limb * (0.10 + 0.55 * u_bass + 0.6 * u_kick);
    col = mix(col, globe, disc);

    // Hairlines: a measuring ring of ticks that read out the spectrum
    float angle = atan(pc.x, pc.y);
    float ticks = 180.0 * (1.0 + step(0.5, u_shot));
    float slot = angle / (2.0 * PI) * ticks;
    float level = u_spectrum[int(clamp(abs(floor(slot) + 0.5) / (ticks * 0.5), 0.0, 1.0) * 63.0)];
    float across = abs(fract(slot) - 0.5) * 2.0 * PI * r / ticks;
    float inner = u_ring + 0.38;
    float tick = smoothstep(px * 1.1, px * 0.3, across)
               * step(inner, r) * step(r, inner + 0.006 + 0.055 * level);
    col += u_scene.x * tick * pal.hot * (0.10 + 0.55 * level + 0.5 * u_hat);

    // Registration crosses for the lattice
    vec2 g = p / 0.68;
    vec2 q = abs(g - floor(g) - 0.5) * 0.68;
    float cross_ = max(step(q.x, px * 0.6) * step(q.y, 0.014), step(q.y, px * 0.6) * step(q.x, 0.014));
    col += u_scene.z * cross_ * pal.hot * (0.10 + 0.5 * u_hat);

    fragColor = vec4(max(col, 0.0), 1.0);
}
