#version 330 core
/*
bloom-grade.frag
Finishes a linear HDR frame: bloom, lens fringing, filmic tone map, vignette, grain.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_bloom0;
uniform sampler2D u_bloom1;
uniform sampler2D u_bloom2;
uniform sampler2D u_bloom3;
uniform sampler2D u_bloom4;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_exposure;
uniform float u_bloom;
uniform float u_fringe;
uniform float u_grain;

float hash(vec3 p) {
    p = fract(p * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}

// Tent filter hides the blocks of the small levels
vec3 soft(sampler2D tex, vec2 uv) {
    vec2 e = 1.0 / vec2(textureSize(tex, 0));
    vec3 c = texture(tex, uv).rgb * 4.0;
    c += (texture(tex, uv + vec2(e.x, 0)).rgb + texture(tex, uv - vec2(e.x, 0)).rgb
        + texture(tex, uv + vec2(0, e.y)).rgb + texture(tex, uv - vec2(0, e.y)).rgb) * 2.0;
    c += texture(tex, uv + e).rgb + texture(tex, uv - e).rgb
       + texture(tex, uv + vec2(e.x, -e.y)).rgb + texture(tex, uv + vec2(-e.x, e.y)).rgb;
    return c / 16.0;
}

vec3 filmic(vec3 x) {
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

void main() {
    vec2 c = v_uv - 0.5;
    vec2 shift = c * dot(c, c) * 0.012 * u_fringe;
    vec3 col = vec3(texture(u_input_texture, v_uv - shift).r,
                    texture(u_input_texture, v_uv).g,
                    texture(u_input_texture, v_uv + shift).b);

    vec3 glow = soft(u_bloom0, v_uv) * 0.10 + soft(u_bloom1, v_uv) * 0.16
              + soft(u_bloom2, v_uv) * 0.22 + soft(u_bloom3, v_uv) * 0.26 + soft(u_bloom4, v_uv) * 0.26;
    col += glow * u_bloom;

    float aspect = u_resolution.x / u_resolution.y;
    float vignette = 1.0 - 0.55 * smoothstep(0.35, 1.15, length(c * vec2(aspect, 1.0)));
    col = filmic(col * u_exposure * vignette);
    col = pow(col, vec3(1.0 / 2.2));

    float g = hash(vec3(gl_FragCoord.xy, mod(floor(u_time * 24.0), 512.0))) - 0.5;
    float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
    col += g * u_grain * 0.055 * (1.0 - 0.7 * luma) * step(0.0001, u_exposure);
    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
