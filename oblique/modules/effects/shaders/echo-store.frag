#version 330 core
/*
echo-store.frag
Copies the input into a slot of the ring, averaging over what each smaller pixel covers.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_source;
uniform vec2 u_offset;  // half a ring pixel, which smooths the stored picture; 0 at full size

void main() {
    fragColor = 0.25 * (texture(u_source, v_uv + u_offset) + texture(u_source, v_uv - u_offset)
                        + texture(u_source, v_uv + vec2(u_offset.x, -u_offset.y))
                        + texture(u_source, v_uv + vec2(-u_offset.x, u_offset.y)));
}
