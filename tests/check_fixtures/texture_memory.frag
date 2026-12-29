#version 330 core
in vec2 v_uv;
out vec4 fragColor;
uniform float u_time;
uniform sampler2D u_copy0;
uniform sampler2D u_copy1;
uniform sampler2D u_copy2;
uniform sampler2D u_copy3;
uniform sampler2D u_copy4;
uniform sampler2D u_copy5;
uniform sampler2D u_copy6;
uniform sampler2D u_copy7;
uniform sampler2D u_copy8;
uniform sampler2D u_copy9;
uniform sampler2D u_copy10;
uniform sampler2D u_copy11;
uniform sampler2D u_copy12;
uniform sampler2D u_copy13;
uniform sampler2D u_copy14;
uniform sampler2D u_copy15;

void main() {
    vec4 sum = vec4(0.0);
    sum += texture(u_copy0, v_uv);
    sum += texture(u_copy1, v_uv);
    sum += texture(u_copy2, v_uv);
    sum += texture(u_copy3, v_uv);
    sum += texture(u_copy4, v_uv);
    sum += texture(u_copy5, v_uv);
    sum += texture(u_copy6, v_uv);
    sum += texture(u_copy7, v_uv);
    sum += texture(u_copy8, v_uv);
    sum += texture(u_copy9, v_uv);
    sum += texture(u_copy10, v_uv);
    sum += texture(u_copy11, v_uv);
    sum += texture(u_copy12, v_uv);
    sum += texture(u_copy13, v_uv);
    sum += texture(u_copy14, v_uv);
    sum += texture(u_copy15, v_uv);
    fragColor = vec4(fract(v_uv.x + u_time * 0.2) * 0.6, sum.r * 0.01, v_uv.y * 0.5, 1.0);
}
