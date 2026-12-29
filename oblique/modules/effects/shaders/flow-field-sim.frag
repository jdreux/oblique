#version 330 core
/*
flow-field-sim.frag
One step of the dye. The previous step (u_previous) is pulled backwards along the velocity field, faded,
and takes up new dye from u_source.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_previous;
uniform sampler2D u_source;
uniform sampler2D u_velocity;
uniform bool u_has_source;
uniform bool u_has_velocity;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_dt;
uniform float u_flow;
uniform float u_curl_scale;
uniform float u_decay;
uniform float u_inject;

#include "noise.glsl"

const float FLOOR = 0.002;  // light lost per second on top of the decay, so that trails end in true black

// The velocity at uv in frame heights per second
vec2 velocity(vec2 uv) {
    if (u_has_velocity) return texture(u_velocity, uv).rg * u_flow;
    // Curl of a potential: divergence-free, so the dye folds into sheets instead of clumping
    vec2 p = (uv * 2.0 - 1.0) * vec2(u_resolution.x / u_resolution.y, 1.0) * u_curl_scale;
    float c = u_time;
    vec2 g = noise_grad(p * 1.5 + vec2(c * 0.11, -c * 0.07)).yz * (0.60 * 1.5)
           + noise_grad(p * 3.7 + vec2(-c * 0.16, c * 0.13) + 17.0).yz * (0.20 * 3.7)
           + noise_grad(p * 9.0 + vec2(c * 0.21, c * 0.19) + 41.0).yz * (0.045 * 9.0);
    return vec2(g.y, -g.x) * 0.14 * u_flow;
}

// Catmull-Rom: keeps filaments sharp over hundreds of resamples
vec3 sample_previous(vec2 uv) {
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
           + texture(u_previous, p12).rgb * w12.x * w12.y
           + texture(u_previous, vec2(p3.x, p12.y)).rgb * w3.x * w12.y
           + texture(u_previous, vec2(p12.x, p3.y)).rgb * w12.x * w3.y;
    float total = w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y;
    return max(s / total, 0.0);
}

void main() {
    vec2 to_uv = vec2(u_resolution.y / u_resolution.x, 1.0);  // from frame heights
    // Midpoint step, so that 30 and 60 frames a second follow the same curves
    vec2 half_way = v_uv - velocity(v_uv) * to_uv * u_dt * 0.5;
    vec2 from = v_uv - velocity(half_way) * to_uv * u_dt;
    vec3 dye = sample_previous(from);
    // Nothing flows in from outside the frame, otherwise edge pixels smear inwards
    vec2 margin = min(from, 1.0 - from) * u_resolution;
    dye *= pow(smoothstep(0.0, 6.0, min(margin.x, margin.y)), u_dt * 60.0);
    dye = max(dye * exp(-u_decay * u_dt) - FLOOR * u_dt, 0.0);

    if (u_has_source) {
        // Dye is taken up unevenly, in fine drifting grains, which the flow draws out into filaments
        vec2 p = (v_uv - 0.5) * vec2(u_resolution.x / u_resolution.y, 1.0);
        float g = noise(p * 110.0 + u_time * vec2(0.35, -0.25));
        float grain = 0.03 + 3.0 * pow(g, 6.0);
        vec3 target = max(texture(u_source, v_uv).rgb, 0.0) * grain;
        // Towards the source and no further, so a source that stands still cannot pile up
        dye += max(target - dye, 0.0) * (1.0 - exp(-u_inject * u_dt));
    }
    fragColor = vec4(min(dye, 32.0), 1.0);
}
