#version 330 core
// The tissue, or only its young parts, as linear light. Read with a cubic filter, as it is computed small.
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_state;
uniform vec2 u_resolution;
uniform float u_young;
uniform float u_intensity;

vec4 cubic(vec2 uv) {
    vec2 size = vec2(textureSize(u_state, 0));
    vec2 p = uv * size - 0.5, i = floor(p), f = p - i;
    vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w3 = f * f * f / 6.0;
    vec2 w1 = 2.0 / 3.0 - 0.5 * f * f * (2.0 - f), w2 = 1.0 - w0 - w1 - w3;
    vec2 g0 = w0 + w1, g1 = w2 + w3;
    vec2 a = (i - 0.5 + w1 / g0) / size, b = (i + 1.5 + w3 / g1) / size;
    return (texture(u_state, a) * g0.x + texture(u_state, vec2(b.x, a.y)) * g1.x) * g0.y
         + (texture(u_state, vec2(a.x, b.y)) * g0.x + texture(u_state, b) * g1.x) * g1.y;
}

void main() {
    vec4 s = cubic(v_uv);
    float h = smoothstep(0.04, 0.36, s.g);
    float light = mix(h * h, s.b * smoothstep(0.0, 0.2, h), u_young) * u_intensity;
    fragColor = vec4(vec3(light), clamp(light, 0.0, 1.0));
}
