#version 330 core
// Square grains of noise that change 60 times a second (times u_speed).
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_grain_rows;  // grains in the frame height
uniform float u_intensity;
uniform float u_color_mode;  // 0 gray, 1 colour
uniform float u_speed;

in vec2 v_uv;
out vec4 fragColor;

// Hash without sine (Dave Hoskins): a value in [0, 1) for each grain and frame
float hash(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.zyx + 31.32);
    return fract((p.x + p.y) * p.z);
}

void main() {
    float frame = mod(floor(u_time * 60.0 * u_speed + 1e-3), 4096.0);
    vec2 cell = floor(v_uv * vec2(u_resolution.x / u_resolution.y, 1.0) * u_grain_rows);
    float n = hash(vec3(cell, frame));
    vec3 colour = vec3(n, hash(vec3(cell + 17.0, frame)), hash(vec3(cell + 42.0, frame)));
    fragColor = vec4(mix(vec3(n), colour, step(0.5, u_color_mode)) * u_intensity, 1.0);
}
