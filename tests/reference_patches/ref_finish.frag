#version 330 core
// Thin bright lines on black, in linear light well above 1, to judge a finishing chain by.
in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform float u_time;

// Coverage of a stroke at distance d, both in frame heights
float stroke(float d, float half_width) {
    float px = 1.0 / u_resolution.y;
    return clamp((half_width - abs(d)) / px + 0.5, 0.0, 1.0);
}

void main() {
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = (v_uv - 0.5) * vec2(aspect, 1.0);
    vec3 col = vec3(0.0);
    col += vec3(3.0, 0.9, 0.3) * stroke(length(p - vec2(0.3 * sin(u_time), 0.0)) - 0.22, 0.005);
    col += vec3(6.0) * stroke(p.y + 0.3, 0.004) * step(abs(p.x), 0.6);
    col += vec3(0.8) * stroke(p.x + 0.62, 0.004) * step(abs(p.y), 0.35);
    col += vec3(0.2, 0.3, 0.45) * stroke(p.y - 0.36, 0.004) * step(abs(p.x), 0.6);
    col += vec3(1.0) * stroke(length(p - vec2(0.62, 0.2)), 0.012);
    fragColor = vec4(col, 1.0);
}
