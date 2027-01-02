#version 330 core
/*
strokes.frag
Light of one stroke: a line with round ends, clean or falling off across its width.
*/
in vec2 v_at;
flat in vec2 v_a;
flat in vec2 v_b;
flat in vec2 v_radius;
flat in vec2 v_light;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform float u_softness;

void main() {
    float px = 1.0 / u_resolution.y;
    vec2 ab = v_b - v_a;
    float h = clamp(dot(v_at - v_a, ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0);
    float d = length(v_at - v_a - h * ab);
    float r = mix(v_radius.x, v_radius.y, h);
    // The share of the pixel that the stroke covers, exact for strokes thinner than a pixel
    float light = clamp((min(d + 0.5 * px, r) - max(d - 0.5 * px, -r)) / px, 0.0, 1.0);
    if (dot(ab, ab) < 1e-10) light *= min(2.0 * r / px, 1.0);  // a dot is thin both ways
    light *= mix(1.0, 1.0 - smoothstep(0.0, 1.0, d / max(r, 1e-6)), u_softness);
    light *= mix(v_light.x, v_light.y, h);
    fragColor = vec4(vec3(light), clamp(light, 0.0, 1.0));
}
