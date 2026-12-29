// Lens effects shared by the finishing shaders.

// Red and blue drift apart towards the edges
vec3 fringe_fetch(sampler2D tex, vec2 uv, float amount) {
    vec2 c = uv - 0.5;
    vec2 shift = c * dot(c, c) * 0.012 * amount;
    return vec3(texture(tex, uv - shift).r, texture(tex, uv).g, texture(tex, uv + shift).b);
}

// Gain that darkens the corners by up to strength
float vignette_gain(vec2 uv, float aspect, float strength) {
    return 1.0 - strength * smoothstep(0.35, 1.15, length((uv - 0.5) * vec2(aspect, 1.0)));
}

// White noise from -0.5 to 0.5, the same for the same pixel and film frame
float film_grain(vec2 pixel, float frame) {
    vec3 p = fract(vec3(pixel, frame) * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z) - 0.5;
}
