#version 330 core
// Minimal Shadertoy-style shader, used to check ShadertoyModule's uniforms.
uniform vec3 iResolution;
uniform float iTime;
out vec4 fragColor;

void main() {
    vec2 uv = gl_FragCoord.xy / iResolution.xy;
    fragColor = vec4(uv, 0.5 + 0.5 * sin(iTime), 1.0);
}
