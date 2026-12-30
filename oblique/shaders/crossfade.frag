#version 330 core

// The fade between two scenes: an even mix of their pictures at u_mix = 0.5.

uniform sampler2D u_from;
uniform sampler2D u_to;
uniform float u_mix;
uniform vec2 u_resolution;

in vec2 v_uv;
out vec4 fragColor;

vec4 picture(sampler2D source) {
    if (textureSize(source, 0) == ivec2(u_resolution)) {
        return texelFetch(source, ivec2(gl_FragCoord.xy), 0);
    }
    return texture(source, v_uv);
}

void main() {
    fragColor = mix(picture(u_from), picture(u_to), u_mix);
}
