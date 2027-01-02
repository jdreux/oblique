#version 330 core
// The Shadertoy-style shader that the catalogue runs ShadertoyModule with: a wavy, hue-shifted input.
uniform vec3 iResolution;
uniform float iTime;
uniform sampler2D iChannel0;

out vec4 outColor;

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    uv.x += 0.04 * sin(uv.y * 18.0 + iTime * 2.0);
    vec3 colour = texture(iChannel0, uv).rgb;
    fragColor = vec4(mix(colour, colour.gbr, 0.5 + 0.5 * sin(iTime)), 1.0);
}

void main() {
    mainImage(outColor, gl_FragCoord.xy);
}
