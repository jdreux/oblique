#version 330 core
/*
bloom-down.frag
Halves the level above (u_source) with a 13-tap filter. Level 0 reads the input
image, which may be many times its size: it keeps only what is above the
threshold and softly limits very bright pixels, so that single sparks do not
flicker the whole glow.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_source;
uniform vec2 u_resolution;
uniform int u_level;
uniform float u_threshold;

vec3 fetch(vec2 uv) {
    vec3 c = texture(u_source, uv).rgb;
    if (u_level > 0) return c;
    c = max(c, 0.0);
    float peak = max(c.r, max(c.g, c.b));
    // Soft knee from half to one and a half times the threshold
    float knee = 0.5 * u_threshold;
    float soft = clamp(peak - u_threshold + knee, 0.0, 2.0 * knee);
    soft = soft * soft / max(4.0 * knee, 1e-5);
    c *= max(soft, peak - u_threshold) / max(peak, 1e-5);
    peak = max(c.r, max(c.g, c.b));
    return c / (1.0 + 0.12 * peak);
}

void main() {
    // One source texel, or a quarter of an output texel if that is more, so that no source pixel is skipped
    vec2 e = max(1.0 / vec2(textureSize(u_source, 0)), 0.25 / u_resolution);
    vec3 c = fetch(v_uv) * 0.125;
    c += (fetch(v_uv + e * vec2(-1, -1)) + fetch(v_uv + e * vec2(1, -1))
        + fetch(v_uv + e * vec2(-1, 1)) + fetch(v_uv + e * vec2(1, 1))) * 0.125;
    c += (fetch(v_uv + e * vec2(-2, 0)) + fetch(v_uv + e * vec2(2, 0))
        + fetch(v_uv + e * vec2(0, -2)) + fetch(v_uv + e * vec2(0, 2))) * 0.0625;
    c += (fetch(v_uv + e * vec2(-2, -2)) + fetch(v_uv + e * vec2(2, -2))
        + fetch(v_uv + e * vec2(-2, 2)) + fetch(v_uv + e * vec2(2, 2))) * 0.03125;
    fragColor = vec4(c, 1.0);
}
