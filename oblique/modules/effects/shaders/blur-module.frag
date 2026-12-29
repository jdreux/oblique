#version 330 core
// One direction of a Gaussian blur.
uniform sampler2D u_input_texture;
uniform vec2 u_step;  // from one sample to the next, in UV
uniform int u_samples;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    vec2 edge = 0.5 / vec2(textureSize(u_input_texture, 0));
    float sigma = max(0.25 * float(u_samples - 1), 0.5);  // the radius is two sigma
    vec4 sum = vec4(0.0);
    float total = 0.0;
    for (int i = 0; i < u_samples; i++) {
        float x = float(i) - 0.5 * float(u_samples - 1);
        float weight = exp(-0.5 * x * x / (sigma * sigma));
        sum += weight * texture(u_input_texture, clamp(v_uv + x * u_step, edge, 1.0 - edge));
        total += weight;
    }
    fragColor = sum / total;
}
