#version 330 core
/*
tear.frag
Slabs of the picture slip along one direction. Which ones, and how far, depends only on u_pattern.
*/
in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_input_texture;
uniform vec2 u_resolution;
uniform float u_amount;   // in frame heights
uniform float u_pattern;
uniform float u_bands;
uniform float u_share;
uniform float u_length;
uniform float u_split;
uniform float u_angle;

float hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}

vec4 whole(vec2 uv) {
    vec2 in_ = clamp((0.5 - abs(uv - 0.5)) * u_resolution + 0.5, 0.0, 1.0);
    return texture(u_input_texture, uv) * in_.x * in_.y;
}

// How far the slab that holds p slips, from -1 to 1
float slip(vec2 p, float bands, float salt) {
    float y = p.y * bands + 40.0, i = floor(y);
    // Each border between two slabs moves by up to 0.4 of a slab, so that no two are as thick
    float low = i + 0.4 * (hash(vec2(i, u_pattern + salt)) * 2.0 - 1.0);
    float high = i + 1.0 + 0.4 * (hash(vec2(i + 1.0, u_pattern + salt)) * 2.0 - 1.0);
    if (y < low) i -= 1.0;
    else if (y > high) i += 1.0;
    vec2 id = vec2(i, u_pattern + salt + 3.0);
    if (hash(id) >= u_share) return 0.0;
    if (u_length < 1.0) {
        float wide = u_resolution.x / u_resolution.y;
        float middle = (hash(id + 19.0) - 0.5) * wide;
        if (abs(p.x - middle) > 0.5 * u_length * wide * (0.4 + 1.2 * hash(id + 29.0))) return 0.0;
    }
    float far = hash(id + 7.0) * 2.0 - 1.0;
    return sign(far) * (0.25 + 0.75 * abs(far));
}

void main() {
    vec2 wide = vec2(u_resolution.x / u_resolution.y, 1.0);
    float a = radians(u_angle);
    vec2 along = vec2(cos(a), sin(a)), across = vec2(-along.y, along.x);
    vec2 p = (v_uv - 0.5) * wide;
    vec2 q = vec2(dot(p, along), dot(p, across));
    // Broad slabs, and thin slivers among them that slip less
    float far = (slip(q, u_bands, 0.0) + 0.35 * slip(q, u_bands * 4.3, 101.0)) * u_amount;
    if (far == 0.0) {
        fragColor = whole(v_uv);
        return;
    }
    vec2 move = along * far / wide, part = along * sign(far) * min(u_split, abs(far)) * 0.5 / wide;
    vec4 mid = whole(v_uv - move);
    if (u_split > 0.0) {
        mid.r = whole(v_uv - move - part).r;
        mid.b = whole(v_uv - move + part).b;
    }
    fragColor = mid;
}
