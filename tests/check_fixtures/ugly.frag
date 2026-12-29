#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;

float noise(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.zyx + 31.32);
    return fract((p.x + p.y) * p.z);
}

void main() {
    // Far over 1 for most pixels, so magenta clips and many end up white.
    float n = noise(vec3(gl_FragCoord.xy, floor(u_time * 30.0)));
    fragColor = vec4(vec3(1.0, 0.35, 1.0) * n * 4.0, 1.0);
}
