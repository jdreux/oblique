// Tent filter, which hides the blocks of the small levels of a bloom pyramid.
vec3 soft(sampler2D tex, vec2 uv) {
    vec2 e = 1.0 / vec2(textureSize(tex, 0));
    vec3 c = texture(tex, uv).rgb * 4.0;
    c += (texture(tex, uv + vec2(e.x, 0)).rgb + texture(tex, uv - vec2(e.x, 0)).rgb
        + texture(tex, uv + vec2(0, e.y)).rgb + texture(tex, uv - vec2(0, e.y)).rgb) * 2.0;
    c += texture(tex, uv + e).rgb + texture(tex, uv - e).rgb
       + texture(tex, uv + vec2(e.x, -e.y)).rgb + texture(tex, uv + vec2(-e.x, e.y)).rgb;
    return c / 16.0;
}
