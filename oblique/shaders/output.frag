#version 330 core

// The output stage: the picture in present, dimmed by master.level and the blackout.

uniform sampler2D u_texture;
uniform float u_gain;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    vec4 color = texelFetch(u_texture, ivec2(gl_FragCoord.xy), 0);
    fragColor = vec4(color.rgb * u_gain, color.a);
}
