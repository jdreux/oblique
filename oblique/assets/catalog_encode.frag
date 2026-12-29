#version 330 core
// Shows the linear light of a module as a picture, in the module catalogue.
uniform sampler2D u_input_texture;

in vec2 v_uv;
out vec4 fragColor;

#include "../shaders/colour.glsl"

void main() {
    fragColor = vec4(linear_to_srgb(clamp(texture(u_input_texture, v_uv).rgb, 0.0, 1.0)), 1.0);
}
