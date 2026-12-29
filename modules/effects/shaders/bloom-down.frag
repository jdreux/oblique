#version 330 core
/*
bloom-down.frag
Halves the level above with a 13-tap filter. Level 0 also softly limits very
bright pixels so that single sparks do not flicker the whole glow.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform int u_level;
uniform sampler2D u_input_texture;
uniform sampler2D u_bloom0;
uniform sampler2D u_bloom1;
uniform sampler2D u_bloom2;
uniform sampler2D u_bloom3;

vec3 fetch(vec2 uv) {
    if (u_level == 0) {
        vec3 c = texture(u_input_texture, uv).rgb;
        return c / (1.0 + 0.12 * max(c.r, max(c.g, c.b)));
    }
    if (u_level == 1) return texture(u_bloom0, uv).rgb;
    if (u_level == 2) return texture(u_bloom1, uv).rgb;
    if (u_level == 3) return texture(u_bloom2, uv).rgb;
    return texture(u_bloom3, uv).rgb;
}

vec2 texel() {
    if (u_level == 0) return 1.0 / vec2(textureSize(u_input_texture, 0));
    if (u_level == 1) return 1.0 / vec2(textureSize(u_bloom0, 0));
    if (u_level == 2) return 1.0 / vec2(textureSize(u_bloom1, 0));
    if (u_level == 3) return 1.0 / vec2(textureSize(u_bloom2, 0));
    return 1.0 / vec2(textureSize(u_bloom3, 0));
}

void main() {
    vec2 e = texel();
    vec3 c = fetch(v_uv) * 0.125;
    c += (fetch(v_uv + e * vec2(-1, -1)) + fetch(v_uv + e * vec2(1, -1))
        + fetch(v_uv + e * vec2(-1, 1)) + fetch(v_uv + e * vec2(1, 1))) * 0.125;
    c += (fetch(v_uv + e * vec2(-2, 0)) + fetch(v_uv + e * vec2(2, 0))
        + fetch(v_uv + e * vec2(0, -2)) + fetch(v_uv + e * vec2(0, 2))) * 0.0625;
    c += (fetch(v_uv + e * vec2(-2, -2)) + fetch(v_uv + e * vec2(2, -2))
        + fetch(v_uv + e * vec2(-2, 2)) + fetch(v_uv + e * vec2(2, 2))) * 0.03125;
    fragColor = vec4(c, 1.0);
}
