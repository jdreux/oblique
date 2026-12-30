#version 330 core
/*
framing.frag
Reads the input as a camera sees it. Outside the input is black, with a clean edge.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform vec2 u_look_at;
uniform vec2 u_place;
uniform float u_zoom;
uniform float u_detail;  // input pixels to one of the frame at a zoom of 1
uniform float u_angle;

// Catmull-Rom in five bilinear reads, which keeps thin lines sharp
vec4 fetch(vec2 uv) {
    vec2 size = vec2(textureSize(u_input_texture, 0));
    vec2 pos = uv * size, c = floor(pos - 0.5) + 0.5, f = pos - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f)), w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f)), w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2, p0 = (c - 1.0) / size, p3 = (c + 2.0) / size, p12 = (c + w2 / w12) / size;
    vec4 s = texture(u_input_texture, vec2(p12.x, p0.y)) * w12.x * w0.y
           + texture(u_input_texture, vec2(p0.x, p12.y)) * w0.x * w12.y
           + texture(u_input_texture, p12) * w12.x * w12.y
           + texture(u_input_texture, vec2(p3.x, p12.y)) * w3.x * w12.y
           + texture(u_input_texture, vec2(p12.x, p3.y)) * w12.x * w3.y;
    return max(s / (w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y), 0.0);
}

void main() {
    vec2 wide = vec2(u_resolution.x / u_resolution.y, 1.0);
    vec2 p = (v_uv - 0.5) * wide - u_place;
    float a = radians(u_angle);
    p = mat2(cos(a), -sin(a), sin(a), cos(a)) * p / u_zoom + u_look_at;
    vec2 uv = p / wide + 0.5;

    vec4 col;
    float many = clamp(u_detail / u_zoom, 1.0, 8.0);  // input pixels to one of the frame, each way
    if (many <= 1.001) {
        col = fetch(uv);
    } else {
        int n = int(ceil(many));
        vec2 dx = dFdx(uv), dy = dFdy(uv);
        col = vec4(0.0);
        for (int i = 0; i < n * n; i++) {
            vec2 o = (vec2(i % n, i / n) + 0.5) / float(n) - 0.5;
            col += texture(u_input_texture, uv + dx * o.x + dy * o.y);
        }
        col /= float(n * n);
    }
    vec2 in_px = (0.5 - abs(uv - 0.5)) * u_resolution * u_zoom;
    // Alpha stays as at the edge: an opaque picture has opaque black around it
    fragColor = vec4(col.rgb * clamp(min(in_px.x, in_px.y) + 0.5, 0.0, 1.0), col.a);
}
