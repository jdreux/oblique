#version 330
/*
Pauric Squares: the input repeated u_tile_size times across and up. Each pixel is the average of
the input texels it covers (up to 8 by 8), so that small copies do not alias. Each tap lies between
four texels and reads them all through the linear filter, so 4 by 4 taps are enough.
*/
uniform vec2 u_resolution;
uniform int u_tile_size;
uniform sampler2D u_texture;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    int taps = clamp((u_tile_size + 1) / 2, 1, 4);
    vec3 color = vec3(0.0);
    for (int y = 0; y < taps; ++y) {
        for (int x = 0; x < taps; ++x) {
            vec2 uv = v_uv + ((vec2(x, y) + 0.5) / float(taps) - 0.5) / u_resolution;
            color += texture(u_texture, fract(uv * float(u_tile_size))).rgb;
        }
    }
    fragColor = vec4(color / float(taps * taps), 1.0);
}
