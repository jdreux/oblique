#version 330 core

// Copies a frame into the picture that is shown: texel for texel at the same size, scaled otherwise.

uniform sampler2D u_texture;
uniform vec2 u_resolution;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    if (textureSize(u_texture, 0) == ivec2(u_resolution)) {
        fragColor = texelFetch(u_texture, ivec2(gl_FragCoord.xy), 0);
    } else {
        fragColor = texture(u_texture, v_uv);
    }
}
