#version 330 core
precision highp float;

uniform sampler2D u_state;       // RGBA32F: pos.xy, vel.xy
uniform ivec2     u_tex_size;    // state texture size
uniform int       u_num_particles;

uniform vec2  u_resolution;      // framebuffer size (px)
uniform float u_point_size_px;   // base point size
uniform float u_size_speed_scale; // size multiplier based on velocity
uniform float u_softness;        // falloff exponent
uniform float u_exposure;        // gain

out vec4 FragColor;

// A gaussian dot averaged over a pixel, so that a dot smaller than a pixel keeps its light
float softDisc(vec2 d, float rPx, float softness) {
    float s2 = max(1e-6, rPx * rPx * 0.25) / softness;
    float v = s2 + 1.0 / 12.0;
    return s2 / v * exp(-dot(d, d) / (2.0 * v));
}

void main() {
    vec2 fragPx = gl_FragCoord.xy;
    float scale = u_resolution.y / 900.0;   // the state is in pixels of a frame 900 high
    float accum = 0.0;

    // Early exit for edge pixels to reduce work
    vec2 edge = min(fragPx, u_resolution - fragPx);
    if (min(edge.x, edge.y) < 10.0 * scale) {
        FragColor = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }

    for (int i = 0; i < u_num_particles; ++i) {
        ivec2 uv = ivec2(i % u_tex_size.x, i / u_tex_size.x);
        vec4 s   = texelFetch(u_state, uv, 0);  // pos.xy, vel.xy
        vec2 d   = s.xy * scale - fragPx;

        float speed = length(s.zw);
        float rPx   = u_point_size_px * scale * (1.0 + u_size_speed_scale * clamp(speed / 400.0, 0.0, 2.0));
        if (abs(d.x) > rPx + 1.0 || abs(d.y) > rPx + 1.0) continue;

        accum += softDisc(d, rPx, clamp(u_softness, 1.0, 8.0));
    }

    float l = u_exposure * accum;   // linear light: overlaps exceed 1
    FragColor = vec4(l, l, l, 1.0);
}
