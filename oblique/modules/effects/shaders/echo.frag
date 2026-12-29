#version 330 core
/*
echo.frag
The input with its delayed copies behind it: each pixel shows the brightest of them.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform sampler2D u_tap1;
uniform sampler2D u_tap2;
uniform sampler2D u_tap3;
uniform sampler2D u_tap4;
uniform sampler2D u_tap5;
uniform sampler2D u_tap6;
uniform sampler2D u_tap7;
uniform float u_weights[7];  // 0 for a copy that is not there
uniform vec2 u_resolution;
uniform float u_zoom;
uniform float u_rotate;     // radians
uniform float u_hue_shift;  // turns

const float TAU = 6.2831853;
const mat3 TO_YIQ = mat3(0.299, 0.5959, 0.2115, 0.587, -0.2746, -0.5227, 0.114, -0.3213, 0.3112);
const mat3 TO_RGB = mat3(1.0, 1.0, 1.0, 0.956, -0.272, -1.106, 0.619, -0.647, 1.703);

// Cubic B-spline in four bilinear reads: thin lines of a small stored copy come out smooth, not stepped
vec4 smooth_fetch(sampler2D tex, vec2 uv) {
    vec2 size = vec2(textureSize(tex, 0));
    vec2 pos = uv * size - 0.5, i = floor(pos), f = pos - i;
    vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0, w3 = f * f * f / 6.0;
    vec2 w1 = 0.5 * f * f * f - f * f + 2.0 / 3.0, w2 = 1.0 - w0 - w1 - w3;
    vec2 s0 = w0 + w1, s1 = w2 + w3;
    vec2 a = (i - 0.5 + w1 / s0) / size, b = (i + 1.5 + w3 / s1) / size;
    return texture(tex, a) * s0.x * s0.y + texture(tex, vec2(b.x, a.y)) * s1.x * s0.y
         + texture(tex, vec2(a.x, b.y)) * s0.x * s1.y + texture(tex, b) * s1.x * s1.y;
}

vec4 copy(sampler2D tap, int k) {
    float weight = u_weights[k - 1];
    if (weight <= 0.0) return vec4(0.0);
    vec2 aspect = vec2(u_resolution.x / u_resolution.y, 1.0);
    float size = pow(u_zoom, float(k)), angle = u_rotate * float(k);
    vec2 p = (v_uv - 0.5) * aspect;
    p = vec2(p.x * cos(angle) + p.y * sin(angle), p.y * cos(angle) - p.x * sin(angle)) / size;
    vec2 uv = p / aspect + 0.5;
    // Nothing from outside the frame, with an edge one pixel soft
    vec2 inside = clamp(min(uv, 1.0 - uv) * u_resolution * size + 0.5, 0.0, 1.0);
    // How many stored pixels an output pixel covers. Under 1, the copy is magnified
    float ratio = float(textureSize(tap, 0).y) / (u_resolution.y * size);
    vec4 c = ratio > 0.99 ? texture(tap, uv) : smooth_fetch(tap, uv);
    c *= inside.x * inside.y;
    vec3 yiq = TO_YIQ * c.rgb;
    float turn = -TAU * u_hue_shift * float(k);  // red towards green
    yiq.yz = mat2(cos(turn), sin(turn), -sin(turn), cos(turn)) * yiq.yz;
    return vec4(max(TO_RGB * yiq, 0.0), c.a) * weight;
}

void main() {
    vec4 c = texture(u_input_texture, v_uv);
    c = max(c, copy(u_tap1, 1));
    c = max(c, copy(u_tap2, 2));
    c = max(c, copy(u_tap3, 3));
    c = max(c, copy(u_tap4, 4));
    c = max(c, copy(u_tap5, 5));
    c = max(c, copy(u_tap6, 6));
    c = max(c, copy(u_tap7, 7));
    fragColor = c;
}
